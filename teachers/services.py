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
