import re

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from courses.choices import LANGUAGES


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", _("Student")
        TEACHER = "teacher", _("Teacher")
        SPONSOR = "sponsor", _("Sponsor")

    role = models.CharField(_("role"), max_length=10, choices=Role.choices, default=Role.STUDENT)
    phone = models.CharField(_("phone"), max_length=15, blank=True)
    district = models.CharField(_("district"), max_length=80, blank=True)
    preferred_language = models.CharField(
        _("preferred language"), max_length=5, choices=LANGUAGES, default="ur"
    )
    birth_year = models.PositiveSmallIntegerField(
        _("year of birth"), null=True, blank=True, validators=[MinValueValidator(1900)]
    )
    accepted_terms_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def is_verified_teacher(self):
        profile = getattr(self, "teacher_profile", None)
        return self.is_teacher and profile is not None and profile.is_active_teacher

    @property
    def requires_two_factor(self):
        """Anyone who can reach staff data: staff, superusers, and users given any permission."""
        return self.is_active and (self.is_staff or self.is_superuser or bool(self.get_all_permissions()))

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def needs_guardian_consent(self):
        """Children (or students of unknown age) need a guardian's consent before talking to a teacher."""
        if not self.is_student:
            return False
        if self.birth_year is None:
            return True
        # Only the year is known: anyone who may still be under the age limit counts as a child.
        return timezone.localdate().year - self.birth_year <= settings.GUARDIAN_CONSENT_UNDER_AGE

    @property
    def guardian_consent_active(self):
        consent = getattr(self, "guardian_consent", None)
        return consent is not None and consent.is_active


def normalize_phone(phone):
    """Pakistani mobile numbers in one form: 03001234567 (also accepts +92 300 1234567, 0092..., 300...)."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0092"):
        digits = digits[4:]
    elif digits.startswith("92") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) == 10 and digits.startswith("3"):
        digits = "0" + digits
    return digits


class GuardianConsent(models.Model):
    """A parent or guardian allows the child to message and call verified teachers (calls are recorded).

    The child's account fills in the form, so it only counts once staff (or a field partner) have confirmed it
    with the guardian, by phone call or in person. Removing a protection needs a new confirmation.
    """

    class Relation(models.TextChoices):
        MOTHER = "mother", _("Mother")
        FATHER = "father", _("Father")
        OTHER = "other", _("Other guardian")

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting for confirmation")
        CONFIRMED = "confirmed", _("Confirmed")
        REJECTED = "rejected", _("Could not be confirmed")

    class Method(models.TextChoices):
        PHONE_CALL = "phone_call", "Phone call to the guardian"
        IN_PERSON = "in_person", "In person (staff or field partner)"

    student = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="guardian_consent")
    guardian_name = models.CharField(_("guardian's name"), max_length=150)
    relation = models.CharField(_("relation to the child"), max_length=10, choices=Relation.choices)
    guardian_phone = models.CharField(_("guardian's phone"), max_length=15)
    female_teachers_only = models.BooleanField(
        _("female teachers only"), default=False,
        help_text=_("Only female teachers can message or call this child."),
    )
    guardian_present_on_calls = models.BooleanField(
        _("a guardian must be with the child during calls"), default=False,
        help_text=_("The child confirms that a guardian is present before joining each call."),
    )
    given_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    confirmation_method = models.CharField(max_length=12, choices=Method.choices, blank=True)
    confirmation_note = models.TextField(
        blank=True, help_text="What the guardian said, e.g. name and relation checked, female-only choice confirmed.",
    )
    # Optional SMS code step (only when an SMS backend is configured).
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    phone_code_hash = models.CharField(max_length=64, blank=True)
    phone_code_sent_at = models.DateTimeField(null=True, blank=True)
    phone_code_attempts = models.PositiveSmallIntegerField(default=0)

    def __str__(self):
        return f"{self.student} — {self.guardian_name} ({self.get_relation_display()})"

    @property
    def is_active(self):
        return self.revoked_at is None and self.status == self.Status.CONFIRMED

    def reset_confirmation(self):
        self.status = self.Status.PENDING
        self.confirmed_at = self.confirmed_by = None
        self.confirmation_method = ""
        self.phone_verified_at = None
        self.phone_code_hash, self.phone_code_sent_at, self.phone_code_attempts = "", None, 0

    def children_on_same_phone(self):
        return GuardianConsent.objects.filter(guardian_phone=self.guardian_phone).exclude(pk=self.pk).count()


class StaffTwoFactor(models.Model):
    """TOTP authenticator app secret for a staff account."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="two_factor")
    secret = models.CharField(max_length=64)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # Last accepted time step, so one code cannot be used twice.
    last_step = models.BigIntegerField(default=0)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return str(self.user)
