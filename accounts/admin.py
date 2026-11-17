from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.utils import timezone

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
    list_display = ("student", "guardian_name", "relation", "guardian_phone", "female_teachers_only", "given_at", "revoked_at")
    list_filter = ("relation", "female_teachers_only")
    search_fields = ("student__username", "guardian_name", "guardian_phone")
    readonly_fields = ("given_at",)
    actions = ["revoke"]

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
