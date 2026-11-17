import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from config.crypto import EncryptedTextField, blind_index
from config.storage import encrypted_storage, private_storage

CNIC_VALIDATOR = RegexValidator(r"^\d{5}-\d{7}-\d$", _("Enter CNIC as 12345-1234567-1."))
DOCUMENT_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "webp"]
VIDEO_EXTENSIONS = ["mp4", "webm", "3gp", "mov", "mkv"]


def teacher_upload_path(instance, filename):
    user_id = instance.user_id if hasattr(instance, "user_id") else instance.profile.user_id
    ext = os.path.splitext(filename)[1].lower()[:6]
    return f"teachers/{user_id}/{uuid.uuid4().hex}{ext}"


def validate_document_size(file):
    if file.size > settings.MAX_DOCUMENT_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(_("File is too large. Maximum size is %(mb)s MB.") % {"mb": settings.MAX_DOCUMENT_UPLOAD_MB})


def validate_video_size(file):
    if file.size > settings.MAX_VIDEO_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(_("Video is too large. Maximum size is %(mb)s MB.") % {"mb": settings.MAX_VIDEO_UPLOAD_MB})


def private_file(verbose_name, extensions, size_validator, encrypted=True, **kwargs):
    return models.FileField(
        verbose_name, upload_to=teacher_upload_path, storage=encrypted_storage if encrypted else private_storage, blank=True,
        validators=[FileExtensionValidator(extensions), size_validator], **kwargs,
    )


class TeacherProfile(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Not submitted")
        SUBMITTED = "submitted", _("Under review")
        APPROVED = "approved", _("Verified")
        REJECTED = "rejected", _("Changes needed")
        SUSPENDED = "suspended", _("Suspended")

    class Gender(models.TextChoices):
        FEMALE = "female", _("Female")
        MALE = "male", _("Male")

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="teacher_profile")
    legal_name = models.CharField(_("full name (as on CNIC)"), max_length=150)
    # Encrypted at rest; cnic_hash (keyed hash) keeps it unique and searchable.
    cnic = EncryptedTextField(_("CNIC number"), null=True, blank=True, validators=[CNIC_VALIDATOR])
    cnic_hash = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    cnic_front = private_file(_("CNIC front photo"), DOCUMENT_EXTENSIONS, validate_document_size)
    cnic_back = private_file(_("CNIC back photo"), DOCUMENT_EXTENSIONS, validate_document_size)
    gender = models.CharField(_("gender"), max_length=6, choices=Gender.choices, blank=True)
    bio = models.TextField(_("about you and your teaching experience"), blank=True)
    years_experience = models.PositiveSmallIntegerField(_("years of teaching experience"), default=0)
    intro_video = private_file(
        _("introduction video (5 to 10 minutes)"), VIDEO_EXTENSIONS, validate_video_size, encrypted=False,
        help_text=_("Introduce yourself, your education and how you teach. Speak in the language you will teach in."),
    )
    intro_video_seconds = models.PositiveIntegerField(null=True, blank=True)
    consent_social_media = models.BooleanField(
        _("share my approved lesson videos on Facebook, Instagram and TikTok"), default=False,
        help_text=_("Lesson videos are always shared on YouTube and other video sites. Social media is optional."),
    )
    agreement_accepted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    review_note = models.TextField(_("review note"), blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.TextField(blank=True)
    # Restored when the suspension is lifted, so lifting never verifies an unreviewed profile.
    status_before_suspension = models.CharField(max_length=10, choices=Status.choices, blank=True)
    # Suspended by a reviewer directly (not by a report): closing a case never lifts it.
    suspension_manual = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.legal_name or self.user.username} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        self.cnic_hash = blind_index(self.cnic)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "cnic" in update_fields:
            kwargs["update_fields"] = set(update_fields) | {"cnic_hash"}
        super().save(*args, **kwargs)

    @property
    def masked_cnic(self):
        return f"*****-*******-{self.cnic[-1]}" if self.cnic else ""

    def valid_police_certificate(self):
        """The newest accepted certificate that has not expired, or None."""
        oldest_valid = timezone.localdate() - timedelta(days=settings.POLICE_CERTIFICATE_VALID_DAYS)
        return (
            self.police_certificates.filter(status=PoliceCertificate.Status.ACCEPTED, issued_on__gte=oldest_valid)
            .order_by("-issued_on").first()
        )

    @property
    def is_active_teacher(self):
        """Verified, not suspended, and with a police character certificate that is still valid."""
        return self.status == self.Status.APPROVED and self.valid_police_certificate() is not None

    @property
    def is_editable(self):
        return self.status in (self.Status.DRAFT, self.Status.REJECTED)

    def missing_items(self):
        """What still blocks submission for review."""
        missing = []
        if not self.legal_name:
            missing.append(_("Full name"))
        if not self.cnic:
            missing.append(_("CNIC number"))
        if not (self.cnic_front and self.cnic_back):
            missing.append(_("CNIC front and back photos"))
        if not self.gender:
            missing.append(_("Gender"))
        if not self.police_certificates.exclude(status=PoliceCertificate.Status.REJECTED).exists():
            missing.append(_("Police character certificate"))
        if not self.credentials.exclude(document="").exists():
            missing.append(_("At least one educational credential with a document"))
        if not self.intro_video:
            missing.append(_("Introduction video"))
        elif self.intro_video_seconds is not None and not (
            settings.INTRO_VIDEO_MIN_SECONDS <= self.intro_video_seconds <= settings.INTRO_VIDEO_MAX_SECONDS
        ):
            missing.append(_("Introduction video must be 5 to 10 minutes long"))
        if not self.agreement_accepted_at:
            missing.append(_("Accept the teacher agreement and code of conduct"))
        return missing


class Credential(models.Model):
    class Kind(models.TextChoices):
        MATRIC = "matric", _("Matric / O-Level")
        INTERMEDIATE = "intermediate", _("Intermediate / A-Level")
        BACHELORS = "bachelors", _("Bachelor's degree")
        MASTERS = "masters", _("Master's degree")
        MPHIL_PHD = "mphil_phd", _("MPhil / PhD")
        BED = "bed", _("B.Ed / M.Ed / ADE")
        CERTIFICATE = "certificate", _("Teaching certificate or training")
        OTHER = "other", _("Other")

    profile = models.ForeignKey(TeacherProfile, on_delete=models.CASCADE, related_name="credentials")
    kind = models.CharField(_("type"), max_length=20, choices=Kind.choices)
    title = models.CharField(_("degree / certificate and subject"), max_length=200)
    institution = models.CharField(_("institution / board"), max_length=200)
    year = models.PositiveSmallIntegerField(_("year"))
    document = private_file(_("document (scan or photo)"), DOCUMENT_EXTENSIONS, validate_document_size)

    class Meta:
        ordering = ["year"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.title}"


class PoliceCertificate(models.Model):
    """Police character certificate. Checked at verification and renewed every 2 years."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Under review")
        ACCEPTED = "accepted", _("Accepted")
        REJECTED = "rejected", _("Rejected")

    profile = models.ForeignKey(TeacherProfile, on_delete=models.CASCADE, related_name="police_certificates")
    document = models.FileField(
        _("police character certificate"), upload_to=teacher_upload_path, storage=encrypted_storage,
        validators=[FileExtensionValidator(DOCUMENT_EXTENSIONS), validate_document_size],
    )
    issued_on = models.DateField(_("date of issue"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    review_note = models.CharField(_("review note"), max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-issued_on"]

    def __str__(self):
        return f"{self.profile} — {self.issued_on} ({self.get_status_display()})"

    @property
    def expires_on(self):
        return self.issued_on + timedelta(days=settings.POLICE_CERTIFICATE_VALID_DAYS)


class Appeal(models.Model):
    """A rejected or suspended teacher asks for the decision to be looked at again, by a different reviewer."""

    class Kind(models.TextChoices):
        REJECTION = "rejection", _("Profile not approved")
        SUSPENSION = "suspension", _("Suspension")

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting for review")
        GRANTED = "granted", _("Granted")
        DENIED = "denied", _("Not granted")

    profile = models.ForeignKey(TeacherProfile, on_delete=models.CASCADE, related_name="appeals")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    # When the appealed decision was made; one appeal per decision.
    decision_at = models.DateTimeField()
    # Who made that decision. They cannot decide the appeal.
    original_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    text = models.TextField(_("why should the decision change?"), max_length=4000)
    document = private_file(_("supporting document (optional)"), DOCUMENT_EXTENSIONS, validate_document_size)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decision_note = models.TextField(blank=True, help_text="Shown to the teacher. Required when the appeal is not granted.")
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [models.UniqueConstraint(fields=["profile", "kind", "decision_at"], name="one_appeal_per_decision")]

    def __str__(self):
        return f"{self.profile} — {self.get_kind_display()} ({self.get_status_display()})"
