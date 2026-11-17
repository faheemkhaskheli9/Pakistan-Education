import os
import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from config.storage import encrypted_storage

from .choices import LANGUAGES, LEVELS, SUBJECTS

YOUTUBE_ID_RE = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/|v/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
VIDEO_EXTENSIONS = ["mp4", "webm", "3gp", "mov", "mkv"]


def youtube_id(url):
    """Return the 11-character video id of a YouTube link, or None."""
    match = YOUTUBE_ID_RE.search(url or "")
    return match.group(1) if match else None


def consent_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()[:6]
    return f"consents/{instance.course.teacher_id}/{uuid.uuid4().hex}{ext}"


def validate_video_size(file):
    limit_mb = settings.MAX_VIDEO_UPLOAD_MB
    if file.size > limit_mb * 1024 * 1024:
        raise ValidationError(_("Video is too large. Maximum size is %(mb)s MB.") % {"mb": limit_mb})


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

    class Review(models.TextChoices):
        DRAFT = "draft", _("Draft")
        PENDING = "pending", _("Waiting for review")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Changes needed")

    # Content safety: a course is checked by our team before children can see it.
    review_status = models.CharField(_("review"), max_length=10, choices=Review.choices, default=Review.DRAFT)
    review_note = models.TextField(_("review note"), blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Lessons or tests changed after approval; reviewers spot-check these.
    changed_since_review = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("course_detail", args=[self.pk])

    @property
    def is_free(self):
        return self.price_pkr == 0

    def mark_changed(self):
        if self.review_status == self.Review.APPROVED and not self.changed_since_review:
            Course.objects.filter(pk=self.pk).update(changed_since_review=True)
            self.changed_since_review = True


class Lesson(models.Model):
    class VideoStatus(models.TextChoices):
        NONE = "none", _("No video")
        PENDING = "pending", _("Waiting for review")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    order = models.PositiveIntegerField(_("order"), default=1)
    title = models.CharField(_("title"), max_length=200)
    body = models.TextField(_("lesson text"), blank=True)
    video_url = models.URLField(
        _("YouTube link"), blank=True, help_text=_("Paste a YouTube link (or another video link).")
    )
    video_file = models.FileField(
        _("recorded video"), upload_to="lessons/video/", blank=True,
        validators=[FileExtensionValidator(VIDEO_EXTENSIONS), validate_video_size],
        help_text=_("Record or upload your own lecture. It is shown to students and paid after review."),
    )
    video_status = models.CharField(
        _("video review"), max_length=10, choices=VideoStatus.choices, default=VideoStatus.NONE
    )
    video_review_note = models.CharField(_("review note"), max_length=255, blank=True)
    own_content_confirmed = models.BooleanField(
        _("I made this video myself. It has no music, videos or pictures copied from other people."), default=False
    )
    shows_child = models.BooleanField(_("a child can be seen or heard in this video"), default=False)
    child_consent_form = models.FileField(
        _("signed consent form from the child's parent or guardian"), upload_to=consent_upload_path,
        storage=encrypted_storage, blank=True,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png", "webp"])],
    )
    copyright_checked = models.BooleanField(
        "Reviewer: copyright checked", default=False,
        help_text="No copied textbooks pages, music or other creators' videos.",
    )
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

    @property
    def youtube_id(self):
        return youtube_id(self.video_url)

    def review_blockers(self):
        """What stops a reviewer from approving this video."""
        blockers = []
        if not self.course.teacher.is_verified_teacher:
            blockers.append("teacher is not verified, is suspended, or the police certificate expired")
        if not self.own_content_confirmed:
            blockers.append("teacher has not confirmed the video is their own work")
        if not self.copyright_checked:
            blockers.append("copyright not checked by the reviewer")
        if self.shows_child and not self.child_consent_form:
            blockers.append("a child appears but there is no guardian consent form")
        return blockers

    @property
    def video_approved(self):
        return bool(self.video_file) and self.video_status == self.VideoStatus.APPROVED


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
