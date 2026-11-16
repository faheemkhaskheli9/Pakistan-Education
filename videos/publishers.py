"""Uploaders for external video platforms and backup storage.

A platform is enabled when its credentials are set (see README). Each publisher
returns a PublishResult; any exception marks the attempt failed and it is retried.
"""
import hashlib
import mimetypes
import os
from dataclasses import dataclass
from urllib.parse import quote

import requests
from django.conf import settings

# YouTube's i18n language codes that match our course languages.
YOUTUBE_LANGUAGES = {"ur", "sd", "ps", "pa", "en"}
CHUNK_SIZE = 16 * 1024 * 1024


class PublishError(Exception):
    pass


@dataclass
class PublishResult:
    external_id: str
    url: str


def _check(response):
    if response.status_code >= 400:
        raise PublishError(f"HTTP {response.status_code}: {response.text[:500]}")
    return response


def video_title(lesson):
    return f"{lesson.title} | {lesson.course.title}"[:100]


def video_description(lesson):
    course = lesson.course
    teacher = course.teacher.get_full_name() or course.teacher.username
    parts = [
        f"{course.title} — {lesson.title}",
        f"{course.get_subject_display()} · {course.get_level_display()} · {course.get_language_display()}",
        f"Teacher: {teacher}",
    ]
    if settings.SITE_URL:
        parts.append(f"{settings.SITE_URL.rstrip('/')}{course.get_absolute_url()}")
    return "\n".join(str(p) for p in parts)[:4900]


def content_type(lesson):
    return mimetypes.guess_type(lesson.video_file.name)[0] or "video/mp4"


class YouTubePublisher:
    platform = "youtube"
    token_url = "https://oauth2.googleapis.com/token"
    upload_url = "https://www.googleapis.com/upload/youtube/v3/videos"

    def __init__(self, session=None):
        self.session = session or requests.Session()

    @staticmethod
    def is_configured():
        return bool(settings.YOUTUBE_CLIENT_ID and settings.YOUTUBE_CLIENT_SECRET and settings.YOUTUBE_REFRESH_TOKEN)

    def access_token(self):
        response = _check(self.session.post(self.token_url, timeout=30, data={
            "client_id": settings.YOUTUBE_CLIENT_ID,
            "client_secret": settings.YOUTUBE_CLIENT_SECRET,
            "refresh_token": settings.YOUTUBE_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        }))
        return response.json()["access_token"]

    def metadata(self, lesson):
        snippet = {
            "title": video_title(lesson),
            "description": video_description(lesson),
            "categoryId": "27",  # Education
            "tags": ["education", "Pakistan", lesson.course.get_subject_display()],
        }
        if lesson.course.language in YOUTUBE_LANGUAGES:
            snippet["defaultLanguage"] = snippet["defaultAudioLanguage"] = lesson.course.language
        return {
            "snippet": {k: (list(map(str, v)) if isinstance(v, list) else str(v)) for k, v in snippet.items()},
            "status": {
                "privacyStatus": settings.YOUTUBE_PRIVACY,
                # Required by YouTube/COPPA for content aimed at children.
                "selfDeclaredMadeForKids": settings.YOUTUBE_MADE_FOR_KIDS,
                "embeddable": True,
            },
        }

    def publish(self, lesson, file, size):
        token = self.access_token()
        auth = {"Authorization": f"Bearer {token}"}
        start = _check(self.session.post(
            self.upload_url,
            params={"uploadType": "resumable", "part": "snippet,status"},
            json=self.metadata(lesson),
            headers={**auth, "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": content_type(lesson)},
            timeout=60,
        ))
        session_url = start.headers["Location"]
        done = _check(self.session.put(
            session_url, data=file, timeout=6 * 3600,
            headers={**auth, "Content-Length": str(size), "Content-Type": content_type(lesson)},
        ))
        video_id = done.json()["id"]
        return PublishResult(video_id, f"https://www.youtube.com/watch?v={video_id}")


class VimeoPublisher:
    platform = "vimeo"
    api = "https://api.vimeo.com"

    def __init__(self, session=None):
        self.session = session or requests.Session()

    @staticmethod
    def is_configured():
        return bool(settings.VIMEO_ACCESS_TOKEN)

    def publish(self, lesson, file, size):
        headers = {
            "Authorization": f"bearer {settings.VIMEO_ACCESS_TOKEN}",
            "Accept": "application/vnd.vimeo.*+json;version=3.4",
        }
        created = _check(self.session.post(f"{self.api}/me/videos", headers=headers, timeout=60, json={
            "upload": {"approach": "tus", "size": size},
            "name": video_title(lesson),
            "description": video_description(lesson),
            "privacy": {"view": settings.VIMEO_PRIVACY, "embed": "public"},
        })).json()
        upload_link = created["upload"]["upload_link"]
        offset = 0
        while offset < size:  # tus protocol: send the file in chunks, resuming at the server's offset.
            file.seek(offset)
            response = _check(self.session.patch(upload_link, data=file.read(CHUNK_SIZE), timeout=600, headers={
                "Tus-Resumable": "1.0.0",
                "Upload-Offset": str(offset),
                "Content-Type": "application/offset+octet-stream",
            }))
            new_offset = int(response.headers["Upload-Offset"])
            if new_offset <= offset:
                raise PublishError("Vimeo upload made no progress")
            offset = new_offset
        video_id = created["uri"].rstrip("/").rsplit("/", 1)[-1]
        return PublishResult(video_id, created["link"])


class ArchiveOrgPublisher:
    """Internet Archive: free, permanent public copy (also playable if other sites are blocked)."""

    platform = "archive_org"
    endpoint = "https://s3.us.archive.org"

    def __init__(self, session=None):
        self.session = session or requests.Session()

    @staticmethod
    def is_configured():
        return bool(settings.ARCHIVE_ORG_ACCESS_KEY and settings.ARCHIVE_ORG_SECRET_KEY)

    @staticmethod
    def _meta(value):
        # Archive.org headers must be ASCII; it decodes uri(...) values.
        return f"uri({quote(str(value), safe='')})"

    def publish(self, lesson, file, size):
        file_hash = hashlib.sha1(lesson.video_file.name.encode()).hexdigest()[:8]
        identifier = f"{settings.ARCHIVE_ORG_PREFIX}-lesson-{lesson.pk}-{file_hash}"
        filename = os.path.basename(lesson.video_file.name)
        _check(self.session.put(f"{self.endpoint}/{identifier}/{quote(filename)}", data=file, timeout=6 * 3600, headers={
            "authorization": f"LOW {settings.ARCHIVE_ORG_ACCESS_KEY}:{settings.ARCHIVE_ORG_SECRET_KEY}",
            "x-archive-auto-make-bucket": "1",
            "x-archive-queue-derive": "1",
            "x-archive-meta-mediatype": "movies",
            "x-archive-meta-collection": settings.ARCHIVE_ORG_COLLECTION,
            "x-archive-meta-title": self._meta(video_title(lesson)),
            "x-archive-meta-description": self._meta(video_description(lesson)),
            "x-archive-meta-language": lesson.course.language,
            "x-archive-meta-subject": "education",
            "Content-Length": str(size),
            "Content-Type": content_type(lesson),
        }))
        return PublishResult(identifier, f"https://archive.org/details/{identifier}")


class S3BackupPublisher:
    """Private backup in any S3-compatible storage (AWS S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO)."""

    platform = "backup"

    def __init__(self, client=None):
        self.client = client

    @staticmethod
    def is_configured():
        return bool(settings.BACKUP_S3_BUCKET)

    def get_client(self):
        if self.client is None:
            import boto3

            self.client = boto3.client(
                "s3",
                endpoint_url=settings.BACKUP_S3_ENDPOINT_URL or None,
                region_name=settings.BACKUP_S3_REGION or None,
                aws_access_key_id=settings.BACKUP_S3_ACCESS_KEY_ID or None,
                aws_secret_access_key=settings.BACKUP_S3_SECRET_ACCESS_KEY or None,
            )
        return self.client

    def publish(self, lesson, file, size):
        key = (
            f"{settings.BACKUP_S3_PREFIX}/course-{lesson.course_id}/lesson-{lesson.pk}/"
            f"{os.path.basename(lesson.video_file.name)}"
        )
        self.get_client().upload_fileobj(file, settings.BACKUP_S3_BUCKET, key, ExtraArgs={
            "ContentType": content_type(lesson),
            "Metadata": {"lesson-id": str(lesson.pk), "course-id": str(lesson.course_id)},
        })
        return PublishResult(key, f"s3://{settings.BACKUP_S3_BUCKET}/{key}")


PUBLISHERS = {cls.platform: cls for cls in (YouTubePublisher, VimeoPublisher, ArchiveOrgPublisher, S3BackupPublisher)}
