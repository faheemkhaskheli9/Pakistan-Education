from django.contrib.auth.models import AbstractUser
from django.db import models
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

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def is_verified_teacher(self):
        profile = getattr(self, "teacher_profile", None)
        return self.is_teacher and profile is not None and profile.status == "approved"

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT
