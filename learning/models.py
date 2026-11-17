from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp", "gif"]
AUDIO_EXTENSIONS = ["webm", "ogg", "mp3", "m4a", "aac", "wav"]


def validate_media_size(file):
    if file.size > settings.MAX_QUIZ_MEDIA_MB * 1024 * 1024:
        raise ValidationError(_("File is too large. Maximum size is %(mb)s MB.") % {"mb": settings.MAX_QUIZ_MEDIA_MB})


def image_field(verbose_name):
    return models.FileField(
        verbose_name, upload_to="quiz/images/", blank=True,
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS), validate_media_size],
    )


class Question(models.Model):
    """A multiple-choice question. With a lesson: that lesson's quiz. Without: the course test, taken before
    the first lesson (baseline) and after the last (final) to measure what the child learned."""

    course = models.ForeignKey("courses.Course", on_delete=models.CASCADE, related_name="questions")
    lesson = models.ForeignKey("courses.Lesson", on_delete=models.CASCADE, null=True, blank=True, related_name="questions")
    order = models.PositiveIntegerField(default=1)
    text = models.CharField(_("question"), max_length=500, blank=True)
    image = image_field(_("picture"))
    audio = models.FileField(
        _("spoken question"), upload_to="quiz/audio/", blank=True,
        validators=[FileExtensionValidator(AUDIO_EXTENSIONS), validate_media_size],
        help_text=_("For children who cannot read yet."),
    )

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.text or f"Question {self.pk}"


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField(_("answer"), max_length=200, blank=True)
    image = image_field(_("answer picture"))
    is_correct = models.BooleanField(default=False)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.text or f"Choice {self.pk}"


class Attempt(models.Model):
    class Kind(models.TextChoices):
        LESSON = "lesson", _("Lesson quiz")
        BASELINE = "baseline", _("Test before the course")
        FINAL = "final", _("Test after the course")

    enrollment = models.ForeignKey("courses.Enrollment", on_delete=models.CASCADE, related_name="attempts")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    lesson = models.ForeignKey("courses.Lesson", on_delete=models.CASCADE, null=True, blank=True, related_name="attempts")
    score = models.PositiveSmallIntegerField()
    total = models.PositiveSmallIntegerField()
    passed = models.BooleanField(default=False)
    answers = models.JSONField(default=dict)  # question id -> chosen choice id
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Course tests are taken once each, so the before/after comparison is fair.
            models.UniqueConstraint(fields=["enrollment", "kind"], condition=~Q(kind="lesson"), name="one_course_test_each"),
        ]

    def __str__(self):
        return f"{self.enrollment} {self.get_kind_display()} {self.score}/{self.total}"

    @property
    def percent(self):
        return round(self.score * 100 / self.total) if self.total else 0


class CourseRating(models.Model):
    """Stars are shown publicly as an average. Comments are seen only by the teacher and staff."""

    enrollment = models.OneToOneField("courses.Enrollment", on_delete=models.CASCADE, related_name="rating")
    stars = models.PositiveSmallIntegerField(_("stars"), validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(_("comment (only the teacher and our team see it)"), blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.enrollment}: {self.stars}★"
