from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.utils import timezone
from django.utils.html import format_html

from . import sms

from .models import GuardianConsent, StaffTwoFactor, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "first_name", "role", "phone", "district", "preferred_language")
    list_filter = ("role", "preferred_language", "is_staff")
    fieldsets = UserAdmin.fieldsets + (
        ("Platform", {"fields": ("role", "phone", "district", "preferred_language", "birth_year", "accepted_terms_at")}),
    )
    readonly_fields = ("accepted_terms_at",)


@admin.register(GuardianConsent)
class GuardianConsentAdmin(admin.ModelAdmin):
    """Confirmation queue: filter 'Waiting for confirmation', call the guardian, write a note, then confirm."""

    list_display = (
        "student", "guardian_name", "relation", "guardian_phone", "female_teachers_only", "status", "phone_checked",
        "same_phone", "given_at", "confirmed_by", "revoked_at",
    )
    list_filter = ("status", "relation", "female_teachers_only")
    search_fields = ("student__username", "guardian_name", "guardian_phone")
    readonly_fields = (
        "student", "guardian_name", "relation", "guardian_phone", "female_teachers_only", "status", "given_at",
        "revoked_at", "confirmed_at", "confirmed_by", "confirmation_method", "phone_verified_at", "same_phone",
    )
    fields = readonly_fields + ("confirmation_note",)
    actions = ["confirm_by_phone", "confirm_in_person", "reject", "revoke"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="SMS code")
    def phone_checked(self, obj):
        return "✓" if obj.phone_verified_at else ("—" if not sms.is_configured() else "no")

    @admin.display(description="Other children on this phone")
    def same_phone(self, obj):
        count = obj.children_on_same_phone()
        if count >= settings.GUARDIAN_PHONE_REVIEW_LIMIT:
            return format_html('<strong style="color:#b00">{} (check)</strong>', count)
        return count

    def _confirm(self, request, queryset, method):
        done, skipped = 0, []
        for consent in queryset.filter(status=GuardianConsent.Status.PENDING, revoked_at__isnull=True):
            if sms.is_configured() and not consent.phone_verified_at:
                skipped.append(f"{consent.student}: SMS code not entered yet")
                continue
            if not consent.confirmation_note.strip():
                skipped.append(f"{consent.student}: write a confirmation note first")
                continue
            consent.status, consent.confirmation_method = GuardianConsent.Status.CONFIRMED, method
            consent.confirmed_at, consent.confirmed_by = timezone.now(), request.user
            consent.save(update_fields=["status", "confirmation_method", "confirmed_at", "confirmed_by"])
            done += 1
            if consent.children_on_same_phone() >= settings.GUARDIAN_PHONE_REVIEW_LIMIT:
                self.message_user(request, f"{consent.student}: this phone is used for many children, check it.", messages.WARNING)
        self.message_user(request, f"{done} consent(s) confirmed.", messages.SUCCESS)
        for line in skipped:
            self.message_user(request, f"Not confirmed — {line}", messages.ERROR)

    @admin.action(description="Confirm: I called the guardian (note written)")
    def confirm_by_phone(self, request, queryset):
        self._confirm(request, queryset, GuardianConsent.Method.PHONE_CALL)

    @admin.action(description="Confirm: checked in person (note written)")
    def confirm_in_person(self, request, queryset):
        self._confirm(request, queryset, GuardianConsent.Method.IN_PERSON)

    @admin.action(description="Could not confirm (wrong number, not the guardian, refused)")
    def reject(self, request, queryset):
        count = queryset.filter(status=GuardianConsent.Status.PENDING).update(
            status=GuardianConsent.Status.REJECTED, confirmed_by=request.user, confirmed_at=timezone.now()
        )
        self.message_user(request, f"{count} consent(s) not confirmed.", messages.WARNING)

    @admin.action(description="Withdraw consent")
    def revoke(self, request, queryset):
        from messaging.calls import end_calls
        from messaging.models import Call

        students = list(queryset.filter(revoked_at__isnull=True).values_list("student", flat=True))
        count = queryset.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
        end_calls(Call.objects.filter(conversation__student__in=students))
        self.message_user(request, f"{count} consent(s) withdrawn.", messages.WARNING)


@admin.register(StaffTwoFactor)
class StaffTwoFactorAdmin(admin.ModelAdmin):
    """New or lost phone: run `manage.py two_factor_setup <username>` on the server."""

    list_display = ("user", "confirmed_at", "locked_until")
    fields = ("user", "confirmed_at", "failed_attempts", "locked_until")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False
