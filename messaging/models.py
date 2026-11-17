import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from config.storage import private_storage

MEDIA_EXTENSIONS = ["webm", "ogg", "mp3", "m4a", "aac", "wav", "mp4", "3gp", "mov"]


def message_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()[:6]
    return f"messages/{instance.conversation_id}/{uuid.uuid4().hex}{ext}"


def validate_media_size(file):
    if file.size > settings.MAX_MESSAGE_MEDIA_MB * 1024 * 1024:
        raise ValidationError(_("File is too large. Maximum size is %(mb)s MB.") % {"mb": settings.MAX_MESSAGE_MEDIA_MB})


class Conversation(models.Model):
    """Private channel between one verified teacher and one of their enrolled students. Kept for safety review."""

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="teacher_conversations")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_conversations")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["teacher", "student"], name="one_conversation_per_pair")]

    def __str__(self):
        return f"{self.teacher} ↔ {self.student}"

    def has_participant(self, user):
        return user.pk in (self.teacher_id, self.student_id)

    def other(self, user):
        return self.student if user.pk == self.teacher_id else self.teacher


class Call(models.Model):
    class Kind(models.TextChoices):
        AUDIO = "audio", _("Audio call")
        VIDEO = "video", _("Video call")

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="calls")
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=5, choices=Kind.choices)
    room_name = models.CharField(max_length=64, unique=True)
    # Where LiveKit writes the recording in the backup bucket.
    recording_path = models.CharField(max_length=255)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    # The guardian chose "a guardian must be with the child during calls": the child confirms before joining.
    guardian_required = models.BooleanField(default=False)
    guardian_confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.conversation} {self.started_at:%Y-%m-%d %H:%M}"

    @property
    def is_active(self):
        limit = timezone.now() - timedelta(minutes=settings.CALL_MAX_MINUTES)
        return self.ended_at is None and self.started_at > limit


class Message(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", _("Text")
        AUDIO = "audio", _("Voice message")
        VIDEO = "video", _("Video message")
        CALL = "call", _("Call")

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages")
    kind = models.CharField(max_length=5, choices=Kind.choices, default=Kind.TEXT)
    text = models.TextField(_("message"), blank=True, max_length=4000)
    media = models.FileField(
        _("voice or video"), upload_to=message_upload_path, storage=private_storage, blank=True,
        validators=[FileExtensionValidator(MEDIA_EXTENSIONS), validate_media_size],
    )
    call = models.ForeignKey(Call, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    flagged = models.BooleanField(default=False)
    flag_reason = models.CharField(max_length=255, blank=True)
    flagged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Automatic screening: categories of words found (e.g. "contact,meeting"). Only prioritises human review.
    screening = models.CharField(max_length=120, blank=True)
    screening_reviewed_at = models.DateTimeField(null=True, blank=True)
    screening_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.sender}: {self.get_kind_display()} {self.created_at:%Y-%m-%d %H:%M}"

    def save(self, *args, **kwargs):
        if self._state.adding and self.text and not self.screening:
            from .screening import screen

            self.screening = ",".join(screen(self.text))
        super().save(*args, **kwargs)


class ScreeningTerm(models.Model):
    """Words and phrases that put a message in the screening queue. Editable by staff in the admin."""

    class Category(models.TextChoices):
        CONTACT = "contact", "Asking for or sharing contact details"
        MEETING = "meeting", "Meeting in person"
        PHOTOS = "photos", "Photos or video"
        MONEY = "money", "Money or gifts"
        SECRECY = "secrecy", "Secrecy"
        OTHER = "other", "Other"

    term = models.CharField(max_length=80, unique=True, help_text="Matched as a whole word or phrase, ignoring case.")
    category = models.CharField(max_length=10, choices=Category.choices)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "term"]

    def __str__(self):
        return self.term

    def save(self, *args, **kwargs):
        self.term = " ".join(self.term.lower().split())
        super().save(*args, **kwargs)


class SafeguardingCase(models.Model):
    """Opened for every reported message. Serious reports about a teacher suspend the teacher at once."""

    class Severity(models.TextChoices):
        NORMAL = "normal", _("Other problem")
        SERIOUS = "serious", _("Serious: abuse, asking to meet, for photos, money or contact details, threats")

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        REFERRED = "referred", _("Referred to police / FIA")
        UPHELD = "upheld", _("Upheld")
        DISMISSED = "dismissed", _("Not upheld")

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="cases")
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    reported_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="safeguarding_cases")
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.NORMAL)
    reason = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    teacher_suspended = models.BooleanField(default=False)
    opened_at = models.DateTimeField(auto_now_add=True)
    review_due_at = models.DateTimeField()
    referred_to = models.CharField(_("referred to"), max_length=120, blank=True, help_text="e.g. FIA Cybercrime Wing, local police station")
    referral_reference = models.CharField(_("complaint / FIR number"), max_length=120, blank=True)
    notes = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-severity", "opened_at"]

    def __str__(self):
        return f"Case {self.pk}: {self.reported_user} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.review_due_at:
            self.review_due_at = timezone.now() + timedelta(hours=settings.SAFEGUARDING_REVIEW_HOURS)
        super().save(*args, **kwargs)

    @property
    def is_overdue(self):
        return self.status == self.Status.OPEN and timezone.now() > self.review_due_at
