from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import TeacherProfile


@transaction.atomic
def suspend(profile, reason, by=None, manual=False):
    """Safeguarding: block messaging, calls, publishing and payouts at once, and hide the teacher's courses.

    Returns True if the teacher is newly suspended. Suspending an already suspended teacher keeps it suspended
    (a manual suspension stays manual).
    """
    from courses.models import Course
    from messaging.calls import end_calls
    from messaging.models import Call
    from videos.models import VideoPublication

    if profile.status == TeacherProfile.Status.SUSPENDED:
        if manual and not profile.suspension_manual:
            profile.suspension_manual = True
            profile.save(update_fields=["suspension_manual"])
        return False
    profile.status_before_suspension = profile.status
    profile.status = TeacherProfile.Status.SUSPENDED
    profile.suspended_at = timezone.now()
    profile.suspension_reason = reason[:2000]
    profile.suspension_manual = manual
    profile.reviewed_by = by
    profile.save(update_fields=[
        "status", "status_before_suspension", "suspended_at", "suspension_reason", "suspension_manual", "reviewed_by",
    ])
    Course.objects.filter(teacher=profile.user, is_published=True).update(is_published=False)
    VideoPublication.objects.filter(
        lesson__course__teacher=profile.user,
        status__in=[VideoPublication.Status.QUEUED, VideoPublication.Status.FAILED, VideoPublication.Status.UPLOADING],
    ).update(status=VideoPublication.Status.CANCELLED, updated_at=timezone.now())
    end_calls(Call.objects.filter(conversation__teacher=profile.user))
    return True


def lift_suspension(profile, by=None):
    """Restore the status the profile had before. Courses stay unpublished until the teacher publishes them again."""
    if profile.status != TeacherProfile.Status.SUSPENDED:
        return False
    profile.status = profile.status_before_suspension or TeacherProfile.Status.DRAFT
    profile.status_before_suspension = ""
    profile.suspension_manual = False
    profile.reviewed_at, profile.reviewed_by = timezone.now(), by
    profile.save(update_fields=["status", "status_before_suspension", "suspension_manual", "reviewed_at", "reviewed_by"])
    return True


def open_decision(profile, now=None):
    """(kind, decision time, reviewer) of a decision the teacher can still appeal, or None."""
    from .models import Appeal

    if profile.status == TeacherProfile.Status.SUSPENDED:
        kind, decided = Appeal.Kind.SUSPENSION, profile.suspended_at
    elif profile.status == TeacherProfile.Status.REJECTED:
        kind, decided = Appeal.Kind.REJECTION, profile.reviewed_at
    else:
        return None
    if decided is None or (now or timezone.now()) > decided + timedelta(days=settings.APPEAL_WINDOW_DAYS):
        return None
    if profile.appeals.filter(kind=kind, decision_at=decided).exists():
        return None
    return kind, decided, profile.reviewed_by


class AppealError(Exception):
    pass


@transaction.atomic
def decide_appeal(appeal, grant, by, now=None):
    """Grant (lift the suspension, or send the profile back to review) or deny. Raises AppealError if not allowed."""
    from messaging.models import SafeguardingCase

    from .models import Appeal

    profile = appeal.profile
    if appeal.status != Appeal.Status.PENDING:
        raise AppealError("already decided")
    if appeal.original_reviewer_id is not None and appeal.original_reviewer_id == by.pk:
        raise AppealError("must be decided by a different reviewer than the original decision")
    if not grant and not appeal.decision_note.strip():
        raise AppealError("write a decision note for the teacher first")
    if grant:
        if appeal.kind == Appeal.Kind.SUSPENSION:
            if profile.status != TeacherProfile.Status.SUSPENDED:
                raise AppealError("the teacher is no longer suspended")
            open_cases = SafeguardingCase.objects.filter(
                reported_user=profile.user,
                status__in=[SafeguardingCase.Status.OPEN, SafeguardingCase.Status.REFERRED],
            )
            if open_cases.exists():
                raise AppealError("close the open safeguarding cases about this teacher first")
            lift_suspension(profile, by=by)
        else:
            if profile.status != TeacherProfile.Status.REJECTED:
                raise AppealError("the profile is no longer rejected")
            profile.status = TeacherProfile.Status.SUBMITTED
            profile.submitted_at = now or timezone.now()
            profile.save(update_fields=["status", "submitted_at"])
    appeal.status = Appeal.Status.GRANTED if grant else Appeal.Status.DENIED
    appeal.decided_at, appeal.decided_by = now or timezone.now(), by
    appeal.save(update_fields=["status", "decided_at", "decided_by"])
