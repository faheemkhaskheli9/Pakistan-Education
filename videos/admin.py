from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html

from .models import VideoPublication


class VideoPublicationInline(admin.TabularInline):
    model = VideoPublication
    extra = 0
    can_delete = False
    fields = ("platform", "status", "link", "attempts", "last_error")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Link")
    def link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.url, obj.url) if obj.url.startswith("http") else obj.url


@admin.register(VideoPublication)
class VideoPublicationAdmin(admin.ModelAdmin):
    list_display = ("lesson", "platform", "status", "url", "attempts", "next_attempt_at", "published_at")
    list_filter = ("platform", "status")
    search_fields = ("lesson__title", "lesson__course__title", "external_id")
    readonly_fields = [f.name for f in VideoPublication._meta.fields]
    actions = ["retry_now", "cancel"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Retry now")
    def retry_now(self, request, queryset):
        count = queryset.exclude(status=VideoPublication.Status.PUBLISHED).exclude(
            lesson__course__teacher__teacher_profile__status="suspended"
        ).update(
            status=VideoPublication.Status.QUEUED, attempts=0, next_attempt_at=timezone.now(), updated_at=timezone.now()
        )
        self.message_user(request, f"{count} upload(s) queued. They run with the next publish_videos job.", messages.SUCCESS)

    @admin.action(description="Cancel upload")
    def cancel(self, request, queryset):
        queryset.filter(status__in=[VideoPublication.Status.QUEUED, VideoPublication.Status.FAILED]).update(
            status=VideoPublication.Status.CANCELLED, updated_at=timezone.now()
        )
