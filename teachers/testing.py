"""Test helpers shared by the apps."""
from django.utils import timezone

from .models import PoliceCertificate, TeacherProfile


def verify_teacher(user, gender="female", **fields):
    """An approved teacher with a valid police certificate."""
    fields.setdefault("legal_name", "T")
    profile = TeacherProfile.objects.create(user=user, status=TeacherProfile.Status.APPROVED, gender=gender, **fields)
    PoliceCertificate.objects.create(
        profile=profile, document="teachers/test/police.pdf", issued_on=timezone.localdate(),
        status=PoliceCertificate.Status.ACCEPTED,
    )
    return profile
