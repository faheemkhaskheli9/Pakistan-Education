from django.contrib import admin

from .models import Attempt, Choice, CourseRating, Question


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 0
    fields = ("text", "image", "is_correct")


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("__str__", "course", "lesson", "order")
    list_filter = ("course__language",)
    search_fields = ("text", "course__title", "lesson__title")
    inlines = [ChoiceInline]


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = ("enrollment", "kind", "lesson", "score", "total", "passed", "created_at")
    list_filter = ("kind", "passed")
    readonly_fields = [f.name for f in Attempt._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(CourseRating)
class CourseRatingAdmin(admin.ModelAdmin):
    list_display = ("enrollment", "stars", "comment", "updated_at")
    list_filter = ("stars",)
    search_fields = ("comment", "enrollment__course__title", "enrollment__course__teacher__username")
    readonly_fields = ("enrollment", "stars", "comment", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False
