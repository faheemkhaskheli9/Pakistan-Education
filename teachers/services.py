from django.db import transaction
from django.utils import timezone

from .models import TeacherProfile


@transaction.atomic
def suspend(profile, reason, by=None):
    """Safeguarding: block messaging, calls, publishing and payouts at once, and hide the teacher's courses."""
    from courses.models import Course
    from videos.models import VideoPublication

    if profile.status == TeacherProfile.Status.SUSPENDED:
        return False
    profile.status = TeacherProfile.Status.SUSPENDED
    profile.suspended_at = timezone.now()
    profile.suspension_reason = reason[:2000]
    profile.reviewed_by = by
    profile.save(update_fields=["status", "suspended_at", "suspension_reason", "reviewed_by"])
    Course.objects.filter(teacher=profile.user, is_published=True).update(is_published=False)
    VideoPublication.objects.filter(
        lesson__course__teacher=profile.user,
        status__in=[VideoPublication.Status.QUEUED, VideoPublication.Status.FAILED],
    ).update(status=VideoPublication.Status.CANCELLED, updated_at=timezone.now())
    return True


def lift_suspension(profile, by=None):
    """The case was not upheld. Courses stay unpublished until the teacher publishes them again."""
    if profile.status != TeacherProfile.Status.SUSPENDED:
        return False
    profile.status = TeacherProfile.Status.APPROVED
    profile.reviewed_at, profile.reviewed_by = timezone.now(), by
    profile.save(update_fields=["status", "reviewed_at", "reviewed_by"])
    return True
