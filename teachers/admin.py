from django.contrib import admin, messages
from django.utils import timezone

from .models import Credential, TeacherProfile


class CredentialInline(admin.TabularInline):
    model = Credential
    extra = 0
    fields = ("kind", "title", "institution", "year", "document")


@admin.register(TeacherProfile)
class TeacherProfileAdmin(admin.ModelAdmin):
    """Verification queue: filter 'Under review', check CNIC, documents and intro video, then approve or reject."""

    list_display = ("user", "legal_name", "cnic", "status", "intro_minutes", "submitted_at", "reviewed_at")
    list_filter = ("status",)
    search_fields = ("legal_name", "cnic", "user__username", "user__phone")
    readonly_fields = ("intro_video_seconds", "submitted_at", "reviewed_at", "reviewed_by")
    inlines = [CredentialInline]
    actions = ["approve", "reject"]

    @admin.display(description="Intro video")
    def intro_minutes(self, obj):
        if obj.intro_video_seconds is None:
            return "—" if not obj.intro_video else "?"
        return f"{obj.intro_video_seconds // 60}:{obj.intro_video_seconds % 60:02d}"

    def _review(self, request, queryset, status):
        return queryset.filter(status=TeacherProfile.Status.SUBMITTED).update(
            status=status, reviewed_at=timezone.now(), reviewed_by=request.user
        )

    @admin.action(description="Approve: verified teacher")
    def approve(self, request, queryset):
        count = self._review(request, queryset, TeacherProfile.Status.APPROVED)
        self.message_user(request, f"{count} teacher(s) verified.", messages.SUCCESS)

    @admin.action(description="Reject: changes needed (write a review note first)")
    def reject(self, request, queryset):
        count = self._review(request, queryset, TeacherProfile.Status.REJECTED)
        self.message_user(request, f"{count} profile(s) sent back to the teacher.", messages.WARNING)

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data and obj.status in (TeacherProfile.Status.APPROVED, TeacherProfile.Status.REJECTED):
            obj.reviewed_at, obj.reviewed_by = timezone.now(), request.user
        super().save_model(request, obj, form, change)
