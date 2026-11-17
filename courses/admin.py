from django.contrib import admin, messages

from earnings.services import record_sale
from videos.admin import VideoPublicationInline
from videos.services import approve_and_publish

from .models import Course, Enrollment, Lesson


class LessonInline(admin.TabularInline):
    model = Lesson
    extra = 0
    fields = ("order", "title", "video_status")
    readonly_fields = ("video_status",)


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    """Review queue for teachers' recorded videos: filter by 'Waiting for review'."""

    list_display = ("title", "course", "teacher", "video_status", "shows_child", "copyright_checked", "video_file")
    list_filter = ("video_status", "shows_child", "course__language")
    search_fields = ("title", "course__title", "course__teacher__username")
    actions = ["approve_video", "reject_video"]
    inlines = [VideoPublicationInline]
    readonly_fields = ("own_content_confirmed",)  # the teacher's own statement

    @admin.display(description="Teacher")
    def teacher(self, obj):
        return obj.course.teacher

    def save_model(self, request, obj, form, change):
        wants_approval = obj.video_file and obj.video_status == Lesson.VideoStatus.APPROVED
        blockers = obj.review_blockers() if wants_approval else []
        if blockers and "video_status" in form.changed_data:
            obj.video_status = Lesson.VideoStatus.PENDING
            self.message_user(request, "Not approved: " + "; ".join(blockers), messages.ERROR)
        super().save_model(request, obj, form, change)
        if wants_approval and not blockers:
            approve_and_publish(obj)

    @admin.action(description="Approve video (I checked copyright and child consent): pay teacher and publish")
    def approve_video(self, request, queryset):
        approved, skipped = 0, []
        for lesson in queryset.filter(video_status=Lesson.VideoStatus.PENDING).exclude(video_file="").select_related("course__teacher"):
            lesson.copyright_checked = True
            blockers = lesson.review_blockers()
            if blockers:
                skipped.append(f"{lesson.title}: {'; '.join(blockers)}")
                continue
            lesson.save(update_fields=["copyright_checked"])
            approve_and_publish(lesson)
            approved += 1
        self.message_user(
            request, f"{approved} video(s) approved and queued for YouTube, other platforms and backup.", messages.SUCCESS,
        )
        for line in skipped:
            self.message_user(request, f"Not approved — {line}", messages.ERROR)

    @admin.action(description="Reject video (add a review note on the lesson page)")
    def reject_video(self, request, queryset):
        count = queryset.filter(video_status=Lesson.VideoStatus.PENDING).update(
            video_status=Lesson.VideoStatus.REJECTED
        )
        self.message_user(request, f"{count} video(s) rejected.", messages.WARNING)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "teacher", "language", "subject", "level", "price_pkr", "is_published")
    list_filter = ("language", "subject", "level", "is_published")
    search_fields = ("title", "teacher__username")
    inlines = [LessonInline]


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "status", "payment_reference", "enrolled_at", "completed_at")
    list_filter = ("status",)
    search_fields = ("student__username", "course__title", "payment_reference")
    actions = ["confirm_payment"]

    @admin.action(description="Confirm payment and activate enrollment")
    def confirm_payment(self, request, queryset):
        count = 0
        for enrollment in queryset.filter(status=Enrollment.Status.AWAITING_PAYMENT):
            enrollment.status = Enrollment.Status.ACTIVE
            enrollment.save(update_fields=["status"])
            record_sale(enrollment)
            count += 1
        self.message_user(request, f"{count} enrollment(s) activated.", messages.SUCCESS)
