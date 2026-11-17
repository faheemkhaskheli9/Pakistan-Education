from django.conf import settings
from django.contrib import admin, messages
from django.db.models import Avg, Count
from django.utils import timezone
from django.utils.html import format_html

from config.crypto import blind_index

from .models import Appeal, Credential, PoliceCertificate, TeacherProfile
from .services import AppealError, decide_appeal, lift_suspension, suspend


class CnicSearchMixin:
    """CNIC numbers are encrypted: an exact CNIC (13 digits, dashes optional) is found through its keyed hash."""

    cnic_hash_lookup = "cnic_hash"

    def get_search_results(self, request, queryset, search_term):
        results, may_have_duplicates = super().get_search_results(request, queryset, search_term)
        digits = "".join(ch for ch in search_term if ch.isdigit())
        if len(digits) == 13:
            results = results | queryset.filter(**{self.cnic_hash_lookup: blind_index(digits)})
        return results, may_have_duplicates


class CredentialInline(admin.TabularInline):
    model = Credential
    extra = 0
    fields = ("kind", "title", "institution", "year", "document")


class PoliceCertificateInline(admin.TabularInline):
    model = PoliceCertificate
    extra = 0
    fields = ("document", "issued_on", "expires", "status", "review_note")
    readonly_fields = ("expires",)

    @admin.display(description="Expires")
    def expires(self, obj):
        return obj.expires_on if obj.pk else "—"


class NeedsReReviewFilter(admin.SimpleListFilter):
    """Low average rating (enough ratings to count) or an upheld safeguarding case."""

    title = "needs re-review"
    parameter_name = "rereview"

    def lookups(self, request, model_admin):
        return [("yes", "Yes")]

    def queryset(self, request, queryset):
        if self.value() != "yes":
            return queryset
        low = queryset.annotate(
            avg_stars=Avg("user__courses__enrollments__rating__stars"),
            ratings=Count("user__courses__enrollments__rating", distinct=True),
        ).filter(avg_stars__lt=settings.RATING_REREVIEW_BELOW, ratings__gte=settings.RATING_REREVIEW_MIN_COUNT)
        upheld = queryset.filter(user__safeguarding_cases__status="upheld")
        return queryset.filter(pk__in=list(low.values_list("pk", flat=True)) + list(upheld.values_list("pk", flat=True)))


@admin.register(TeacherProfile)
class TeacherProfileAdmin(CnicSearchMixin, admin.ModelAdmin):
    """Verification queue: filter 'Under review', check CNIC, police certificate, documents and intro video."""

    list_display = ("user", "legal_name", "masked_cnic", "gender", "status", "intro_minutes", "police_certificate", "rating", "submitted_at", "reviewed_at")
    list_filter = ("status", "gender", NeedsReReviewFilter)
    search_fields = ("legal_name", "user__username", "user__phone")
    # Status changes only through the actions, so suspension and certificate checks always run.
    readonly_fields = (
        "status", "intro_video_seconds", "agreement_accepted_at", "submitted_at", "reviewed_at", "reviewed_by",
        "suspended_at", "suspension_reason", "status_before_suspension", "suspension_manual",
    )
    inlines = [CredentialInline, PoliceCertificateInline]
    actions = ["approve", "reject", "suspend_teachers", "lift_suspensions"]

    @admin.display(description="CNIC")
    def masked_cnic(self, obj):
        return obj.masked_cnic

    @admin.display(description="Intro video")
    def intro_minutes(self, obj):
        if obj.intro_video_seconds is None:
            return "—" if not obj.intro_video else "?"
        return f"{obj.intro_video_seconds // 60}:{obj.intro_video_seconds % 60:02d}"

    @admin.display(description="Rating")
    def rating(self, obj):
        from learning.models import CourseRating

        summary = CourseRating.objects.filter(enrollment__course__teacher=obj.user).aggregate(a=Avg("stars"), n=Count("id"))
        return f"{summary['a']:.1f} ★ ({summary['n']})" if summary["n"] else "—"

    @admin.display(description="Police certificate valid until")
    def police_certificate(self, obj):
        valid = obj.valid_police_certificate()
        return valid.expires_on if valid else format_html('<strong style="color:#b00">{}</strong>', "missing / expired")

    def _review(self, request, queryset, status):
        return queryset.filter(status=TeacherProfile.Status.SUBMITTED).update(
            status=status, reviewed_at=timezone.now(), reviewed_by=request.user
        )

    @admin.action(description="Approve: verified teacher (also accepts the police certificate under review)")
    def approve(self, request, queryset):
        for profile in queryset.filter(status=TeacherProfile.Status.SUBMITTED):
            # Only the certificate the reviewer saw: it was uploaded before the profile was submitted (and locked).
            profile.police_certificates.filter(
                status=PoliceCertificate.Status.PENDING, uploaded_at__lte=profile.submitted_at or timezone.now()
            ).update(status=PoliceCertificate.Status.ACCEPTED, reviewed_at=timezone.now(), reviewed_by=request.user)
        count = self._review(request, queryset, TeacherProfile.Status.APPROVED)
        self.message_user(request, f"{count} teacher(s) verified.", messages.SUCCESS)

    @admin.action(description="Reject: changes needed (write a review note first)")
    def reject(self, request, queryset):
        count = self._review(request, queryset, TeacherProfile.Status.REJECTED)
        self.message_user(request, f"{count} profile(s) sent back to the teacher.", messages.WARNING)

    @admin.action(description="Suspend (safeguarding): block messaging, calls, publishing and payouts")
    def suspend_teachers(self, request, queryset):
        count = sum(suspend(p, "Suspended by reviewer", by=request.user, manual=True) for p in queryset)
        self.message_user(request, f"{count} teacher(s) suspended and their courses hidden.", messages.WARNING)

    @admin.action(description="Lift suspension")
    def lift_suspensions(self, request, queryset):
        count = sum(lift_suspension(p, by=request.user) for p in queryset)
        self.message_user(request, f"{count} suspension(s) lifted.", messages.SUCCESS)



@admin.register(PoliceCertificate)
class PoliceCertificateAdmin(CnicSearchMixin, admin.ModelAdmin):
    """Renewals: filter 'Under review' and accept or reject."""

    list_display = ("profile", "issued_on", "expires_on", "status", "uploaded_at", "reviewed_by")
    list_filter = ("status",)
    search_fields = ("profile__legal_name", "profile__user__username")
    cnic_hash_lookup = "profile__cnic_hash"
    readonly_fields = ("profile", "uploaded_at", "reviewed_at", "reviewed_by")
    actions = ["accept", "reject"]

    def has_add_permission(self, request):
        return False  # teachers upload certificates themselves

    def _review(self, request, queryset, status):
        return queryset.filter(status=PoliceCertificate.Status.PENDING).update(
            status=status, reviewed_at=timezone.now(), reviewed_by=request.user
        )

    @admin.action(description="Accept certificate")
    def accept(self, request, queryset):
        self.message_user(request, f"{self._review(request, queryset, PoliceCertificate.Status.ACCEPTED)} accepted.", messages.SUCCESS)

    @admin.action(description="Reject certificate (write a review note first)")
    def reject(self, request, queryset):
        self.message_user(request, f"{self._review(request, queryset, PoliceCertificate.Status.REJECTED)} rejected.", messages.WARNING)


@admin.register(Appeal)
class AppealAdmin(admin.ModelAdmin):
    """Appeals from rejected or suspended teachers. Decided by a different reviewer than the original decision."""

    list_display = ("profile", "kind", "status", "submitted_at", "original_reviewer", "decided_by")
    list_filter = ("status", "kind")
    search_fields = ("profile__legal_name", "profile__user__username", "text")
    readonly_fields = (
        "profile", "kind", "decision_at", "original_reviewer", "text", "document", "status", "submitted_at",
        "decided_at", "decided_by", "suspension_reason", "review_note",
    )
    fields = readonly_fields + ("decision_note",)
    actions = ["grant", "deny"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Suspension reason")
    def suspension_reason(self, obj):
        return obj.profile.suspension_reason

    @admin.display(description="Review note")
    def review_note(self, obj):
        return obj.profile.review_note

    def _decide(self, request, queryset, grant):
        done = 0
        for appeal in queryset.select_related("profile"):
            try:
                decide_appeal(appeal, grant, request.user)
                done += 1
            except AppealError as error:
                self.message_user(request, f"{appeal}: {error}.", messages.ERROR)
        return done

    @admin.action(description="Grant: lift the suspension / send the profile back to review")
    def grant(self, request, queryset):
        self.message_user(request, f"{self._decide(request, queryset, True)} appeal(s) granted.", messages.SUCCESS)

    @admin.action(description="Do not grant (write a decision note first)")
    def deny(self, request, queryset):
        self.message_user(request, f"{self._decide(request, queryset, False)} appeal(s) not granted.", messages.WARNING)
