from django.contrib import admin, messages

from earnings.services import record_sale

from .models import Course, Enrollment, Lesson


class LessonInline(admin.TabularInline):
    model = Lesson
    extra = 0
    fields = ("order", "title")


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
