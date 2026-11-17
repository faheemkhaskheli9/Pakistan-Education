from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from courses.models import Enrollment

NOT_ALLOWED = _("You cannot send messages in this conversation.")
NEEDS_CONSENT = _("A parent or guardian must give consent before this child can message or call a teacher.")
CONSENT_PENDING = _("Guardian consent is waiting for confirmation by our team.")
FEMALE_ONLY = _("This child's guardian chose female teachers only.")
OUTSIDE_HOURS = _("Calls are allowed only between %(start)s:00 and %(end)s:00.")
GUARDIAN_NEEDED = _("Your guardian asked to be with you during calls. Ask them to sit with you, then tick the box.")


def block_reason(teacher, student):
    """Why this teacher and student may not talk, or None. Checked on the server for every message and call."""
    if not (
        teacher.is_verified_teacher
        and student.is_student
        and Enrollment.objects.filter(student=student, course__teacher=teacher).exists()
    ):
        return NOT_ALLOWED
    consent = getattr(student, "guardian_consent", None)
    if student.needs_guardian_consent and not student.guardian_consent_active:
        if consent is not None and consent.revoked_at is None and consent.status == consent.Status.PENDING:
            return CONSENT_PENDING
        return NEEDS_CONSENT
    if consent is not None and consent.is_active and consent.female_teachers_only and teacher.teacher_profile.gender != "female":
        return FEMALE_ONLY
    return None


def can_message(teacher, student):
    return block_reason(teacher, student) is None


def guardian_required(student):
    """The guardian chose to be present during calls."""
    consent = getattr(student, "guardian_consent", None)
    return bool(consent is not None and consent.is_active and consent.guardian_present_on_calls)


def call_block_reason(teacher, student, now=None):
    reason = block_reason(teacher, student)
    if reason:
        return reason
    hour = timezone.localtime(now).hour
    if not (settings.CALL_HOURS_START <= hour < settings.CALL_HOURS_END):
        return OUTSIDE_HOURS % {"start": settings.CALL_HOURS_START, "end": settings.CALL_HOURS_END}
    return None


def seconds_left_in_call_hours(now=None):
    now = timezone.localtime(now)
    end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=settings.CALL_HOURS_END)
    return max(int((end - now).total_seconds()), 0)


def call_seconds_left(call, now=None):
    limit = call.started_at + timedelta(minutes=settings.CALL_MAX_MINUTES)
    return max(int((limit - (now or timezone.now())).total_seconds()), 0)
