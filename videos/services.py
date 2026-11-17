import logging
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from config.media import to_mp4
from earnings.services import approve_video_lesson

from .models import VideoPublication
from .platforms import PUBLISHERS, SOCIAL_PLATFORMS
from .publishers import PublishError

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 6
STUCK_AFTER = timedelta(hours=8)
# The order platforms are offered to students: first published one is the main player.
PLAYBACK_ORDER = [
    VideoPublication.Platform.YOUTUBE,
    VideoPublication.Platform.VIMEO,
    VideoPublication.Platform.DAILYMOTION,
    VideoPublication.Platform.ARCHIVE_ORG,
]


def enabled_platforms():
    return [name for name, publisher in PUBLISHERS.items() if publisher.is_configured()]


def social_consent(lesson):
    profile = getattr(lesson.course.teacher, "teacher_profile", None)
    return bool(profile and profile.consent_social_media)


def teacher_suspended(lesson):
    profile = getattr(lesson.course.teacher, "teacher_profile", None)
    return profile is not None and profile.status == profile.Status.SUSPENDED


def queue_publications(lesson):
    """Queue uploads of the lesson's current video to every configured platform."""
    if not lesson.video_approved:
        return []
    consent = social_consent(lesson)
    return [
        VideoPublication.objects.get_or_create(lesson=lesson, platform=platform, source_file=lesson.video_file.name)[0]
        for platform in enabled_platforms()
        if consent or platform not in SOCIAL_PLATFORMS
    ]


@contextmanager
def open_video(lesson, publisher):
    """The lesson video as an open file and its size, converted to MP4 for platforms that need it."""
    field = lesson.video_file
    if getattr(publisher, "needs_mp4", False) is not True or (
        not shutil.which("ffmpeg") and field.name.lower().endswith(".mp4")
    ):
        with field.open("rb") as file:
            yield file, field.size
        return
    if not shutil.which("ffmpeg"):
        raise PublishError("ffmpeg is needed to convert this video to MP4")
    with tempfile.TemporaryDirectory() as tmp:
        source = os.path.join(tmp, "source" + os.path.splitext(field.name)[1])
        with field.open("rb") as src, open(source, "wb") as dst:
            for chunk in src.chunks():
                dst.write(chunk)
        target = os.path.join(tmp, "video.mp4")
        to_mp4(source, target)
        with open(target, "rb") as file:
            yield file, os.path.getsize(target)


@transaction.atomic
def approve_and_publish(lesson):
    """Manual review passed: pay the teacher and queue the video for YouTube, other platforms and backup."""
    blockers = lesson.review_blockers()
    if blockers:
        raise ValueError("Video cannot be approved: " + "; ".join(blockers))
    earning = approve_video_lesson(lesson)
    queue_publications(lesson)
    return earning


def _backoff(attempts):
    return timedelta(minutes=5 * 2 ** (attempts - 1))


def publish_one(publication, publisher=None):
    lesson = publication.lesson
    now = timezone.now()
    if (
        not lesson.video_approved
        or lesson.video_file.name != publication.source_file
        or (publication.platform in SOCIAL_PLATFORMS and not social_consent(lesson))
        or teacher_suspended(lesson)
    ):
        # Replaced, un-approved, consent withdrawn or teacher suspended after review: never upload.
        publication.status = VideoPublication.Status.CANCELLED
        publication.updated_at = now
        publication.save(update_fields=["status", "updated_at"])
        return publication
    try:
        if publisher is None:
            if not PUBLISHERS[publication.platform].is_configured():
                raise PublishError(f"{publication.get_platform_display()} credentials are not set")
            publisher = PUBLISHERS[publication.platform]()
        with open_video(lesson, publisher) as (file, size):
            result = publisher.publish(lesson, file, size)
    except Exception as exc:  # noqa: BLE001 - any failure is retried later
        log.warning("Publishing %s failed: %s", publication, exc)
        publication.attempts += 1
        publication.status = VideoPublication.Status.FAILED
        publication.last_error = str(exc)[:2000]
        publication.next_attempt_at = now + _backoff(publication.attempts)
    else:
        publication.status = VideoPublication.Status.PUBLISHED
        publication.external_id = result.external_id
        publication.url = result.url
        publication.last_error = ""
        publication.published_at = now
    publication.updated_at = timezone.now()
    publication.save()
    return publication


def process_due(limit=10):
    """Upload queued and retry-due publications. Run from cron: `manage.py publish_videos`."""
    now = timezone.now()
    VideoPublication.objects.filter(
        status=VideoPublication.Status.UPLOADING, updated_at__lt=now - STUCK_AFTER
    ).update(status=VideoPublication.Status.FAILED, last_error="Worker stopped during upload", updated_at=now)

    due = VideoPublication.objects.filter(
        status__in=[VideoPublication.Status.QUEUED, VideoPublication.Status.FAILED],
        attempts__lt=MAX_ATTEMPTS,
        next_attempt_at__lte=now,
    ).order_by("next_attempt_at")[:limit]
    done = []
    for publication in due:
        # Claim the row so two workers never upload the same video.
        claimed = VideoPublication.objects.filter(pk=publication.pk, status=publication.status).update(
            status=VideoPublication.Status.UPLOADING, updated_at=timezone.now()
        )
        if claimed:
            publication.refresh_from_db()
            done.append(publish_one(publication))
    return done


def playback_options(lesson):
    """Published copies of the lesson's current video, best first, for the lesson page."""
    if not lesson.video_approved:
        return []
    published = {
        p.platform: p
        for p in lesson.publications.filter(
            status=VideoPublication.Status.PUBLISHED, source_file=lesson.video_file.name
        )
    }
    return [published[p] for p in PLAYBACK_ORDER if p in published]
