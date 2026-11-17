from django.contrib import admin, messages
from django.utils import timezone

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
    """Content review: filter 'Waiting for review', read the lessons and tests, then approve or reject with a note.
    'Changed since review' lists approved courses whose lessons or tests were edited later, for spot checks."""

    list_display = ("title", "teacher", "language", "subject", "level", "price_pkr", "review_status", "changed_since_review", "is_published")
    list_filter = ("review_status", "changed_since_review", "language", "subject", "level", "is_published")
    search_fields = ("title", "teacher__username")
    readonly_fields = ("review_status", "reviewed_at", "reviewed_by", "is_published")
    inlines = [LessonInline]
    actions = ["approve_course", "reject_course", "mark_changes_checked"]

    @admin.action(description="Approve and publish (I checked lessons, videos and tests)")
    def approve_course(self, request, queryset):
        approved, skipped = 0, []
        for course in queryset.filter(review_status=Course.Review.PENDING).select_related("teacher"):
            if not course.teacher.is_verified_teacher:
                skipped.append(course.title)
                continue
            course.review_status, course.is_published, course.changed_since_review = Course.Review.APPROVED, True, False
            course.reviewed_at, course.reviewed_by = timezone.now(), request.user
            course.save(update_fields=["review_status", "is_published", "changed_since_review", "reviewed_at", "reviewed_by"])
            approved += 1
        self.message_user(request, f"{approved} course(s) approved and published.", messages.SUCCESS)
        for title in skipped:
            self.message_user(request, f"Not approved — {title}: teacher is not verified or is suspended.", messages.ERROR)

    @admin.action(description="Changes needed (write a review note first)")
    def reject_course(self, request, queryset):
        count = queryset.filter(review_status=Course.Review.PENDING).update(
            review_status=Course.Review.REJECTED, reviewed_at=timezone.now(), reviewed_by=request.user
        )
        self.message_user(request, f"{count} course(s) sent back to the teacher.", messages.WARNING)

    @admin.action(description="Changes since review checked")
    def mark_changes_checked(self, request, queryset):
        count = queryset.filter(changed_since_review=True).update(
            changed_since_review=False, reviewed_at=timezone.now(), reviewed_by=request.user
        )
        self.message_user(request, f"{count} course(s) marked as checked.", messages.SUCCESS)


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
