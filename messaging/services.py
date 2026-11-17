from django.db.models import Q
from django.utils import timezone

from teachers.services import lift_suspension

from .models import SafeguardingCase

STILL_ACTIVE = [SafeguardingCase.Status.OPEN, SafeguardingCase.Status.REFERRED, SafeguardingCase.Status.UPHELD]


def close_case(case, status, by):
    """Close a case. 'Not upheld' lifts the suspension only if nothing else keeps the teacher suspended."""
    case.status, case.handled_by = status, by
    case.closed_at = timezone.now() if status in (SafeguardingCase.Status.UPHELD, SafeguardingCase.Status.DISMISSED) else None
    case.save(update_fields=["status", "handled_by", "closed_at"])
    if status == SafeguardingCase.Status.DISMISSED:
        maybe_lift(case.reported_user, by)


def maybe_lift(user, by):
    profile = getattr(user, "teacher_profile", None)
    if profile is None or profile.status != profile.Status.SUSPENDED or profile.suspension_manual:
        return False
    other = SafeguardingCase.objects.filter(reported_user=user, status__in=STILL_ACTIVE).filter(
        Q(teacher_suspended=True) | Q(severity=SafeguardingCase.Severity.SERIOUS)
    )
    if other.exists():
        return False
    return lift_suspension(profile, by=by)
