from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .choices import LANGUAGES, LEVELS, SUBJECTS


class Course(models.Model):
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="courses")
    title = models.CharField(_("title"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    language = models.CharField(_("language"), max_length=5, choices=LANGUAGES, default="ur")
    subject = models.CharField(_("subject"), max_length=20, choices=SUBJECTS)
    level = models.CharField(_("level"), max_length=20, choices=LEVELS)
    price_pkr = models.PositiveIntegerField(
        _("price (PKR)"), default=0, help_text=_("0 means free. Keep it low or free for children.")
    )
    is_published = models.BooleanField(_("published"), default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("course_detail", args=[self.pk])

    @property
    def is_free(self):
        return self.price_pkr == 0


class Lesson(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    order = models.PositiveIntegerField(_("order"), default=1)
    title = models.CharField(_("title"), max_length=200)
    body = models.TextField(_("lesson text"), blank=True)
    video_url = models.URLField(_("video link"), blank=True)
    audio = models.FileField(
        _("audio"), upload_to="lessons/audio/", blank=True,
        help_text=_("Short voice recording, useful for children who cannot read yet."),
    )

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return f"{self.course} - {self.title}"

    def get_absolute_url(self):
        return reverse("lesson_detail", args=[self.pk])


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        AWAITING_PAYMENT = "awaiting_payment", _("Awaiting payment")

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    payment_reference = models.CharField(_("payment reference"), max_length=64, blank=True)
    enrolled_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "course"], name="unique_enrollment")]

    def __str__(self):
        return f"{self.student} in {self.course}"

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    def progress_percent(self):
        total = self.course.lessons.count()
        if not total:
            return 0
        return round(self.lesson_progress.count() * 100 / total)

    def mark_lesson_complete(self, lesson):
        """Record a finished lesson; returns True if this completed the course."""
        LessonProgress.objects.get_or_create(enrollment=self, lesson=lesson)
        if self.completed_at is None and self.lesson_progress.count() >= self.course.lessons.count():
            self.completed_at = timezone.now()
            self.save(update_fields=["completed_at"])
            return True
        return False


class LessonProgress(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="lesson_progress")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="progress")
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["enrollment", "lesson"], name="unique_lesson_progress")]
