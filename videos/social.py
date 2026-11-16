"""Social and community video platforms: Facebook Page, Instagram Reels, TikTok, Dailymotion.

These need MP4 (H.264/AAC); publish_one converts other formats with ffmpeg first (needs_mp4).
Facebook, Instagram and TikTok are 13+ platforms: they are used for outreach to parents and
teachers, are only used when the teacher consented, and are never linked from children's lesson pages.
"""
import time
from datetime import timedelta

import requests
from django.conf import settings
from django.utils import timezone

from .models import PlatformToken
from .publishers import PublishError, PublishResult, _check, video_description, video_title

CHUNK = 8 * 1024 * 1024


def social_caption(lesson, limit=2200):
    course = lesson.course
    tags = " ".join(f"#{t}" for t in ("education", "Pakistan", "learning", course.subject))
    return f"{video_title(lesson)}\n\n{video_description(lesson)}\n\n{tags}"[:limit]


def _graph(path=""):
    return f"https://graph.facebook.com/{settings.FACEBOOK_GRAPH_VERSION}/{path}"


class _Polling:
    """Some platforms process the video before it can be published; poll until done."""

    poll_interval = 10

    def __init__(self, session=None, sleep=time.sleep):
        self.session = session or requests.Session()
        self.sleep = sleep

    def wait(self, check, what):
        deadline = time.monotonic() + settings.SOCIAL_PROCESSING_TIMEOUT
        while True:
            if check():
                return
            if time.monotonic() > deadline:
                raise PublishError(f"{what} still processing after {settings.SOCIAL_PROCESSING_TIMEOUT} s")
            self.sleep(self.poll_interval)


class FacebookPublisher(_Polling):
    """Facebook Page video via the Graph API resumable upload (start / transfer / finish)."""

    platform = "facebook"
    needs_mp4 = True
    social = True

    @staticmethod
    def is_configured():
        return bool(settings.FACEBOOK_PAGE_ID and settings.FACEBOOK_PAGE_ACCESS_TOKEN)

    def publish(self, lesson, file, size):
        url = f"https://graph-video.facebook.com/{settings.FACEBOOK_GRAPH_VERSION}/{settings.FACEBOOK_PAGE_ID}/videos"
        token = settings.FACEBOOK_PAGE_ACCESS_TOKEN
        start = _check(self.session.post(url, timeout=60, data={
            "access_token": token, "upload_phase": "start", "file_size": size,
        })).json()
        session_id, video_id = start["upload_session_id"], start["video_id"]
        begin, end = int(start["start_offset"]), int(start["end_offset"])
        while begin < end:
            file.seek(begin)
            step = _check(self.session.post(url, timeout=600, data={
                "access_token": token, "upload_phase": "transfer", "upload_session_id": session_id, "start_offset": begin,
            }, files={"video_file_chunk": ("chunk", file.read(end - begin), "application/octet-stream")})).json()
            new_begin, end = int(step["start_offset"]), int(step["end_offset"])
            if new_begin <= begin:
                raise PublishError("Facebook upload made no progress")
            begin = new_begin
        _check(self.session.post(url, timeout=60, data={
            "access_token": token, "upload_phase": "finish", "upload_session_id": session_id,
            "title": video_title(lesson), "description": social_caption(lesson, 5000), "published": "true",
        }))
        return PublishResult(str(video_id), f"https://www.facebook.com/{settings.FACEBOOK_PAGE_ID}/videos/{video_id}/")


class InstagramPublisher(_Polling):
    """Instagram Reel on a Business/Creator account linked to the Facebook Page."""

    platform = "instagram"
    needs_mp4 = True
    social = True

    @staticmethod
    def is_configured():
        return bool(settings.INSTAGRAM_USER_ID and (settings.INSTAGRAM_ACCESS_TOKEN or settings.FACEBOOK_PAGE_ACCESS_TOKEN))

    @staticmethod
    def token():
        return settings.INSTAGRAM_ACCESS_TOKEN or settings.FACEBOOK_PAGE_ACCESS_TOKEN

    def publish(self, lesson, file, size):
        token = self.token()
        container = _check(self.session.post(_graph(f"{settings.INSTAGRAM_USER_ID}/media"), timeout=60, data={
            "access_token": token, "media_type": "REELS", "upload_type": "resumable",
            "caption": social_caption(lesson), "share_to_feed": "true",
        })).json()
        container_id = container["id"]
        _check(self.session.post(container["uri"], data=file, timeout=6 * 3600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
        }))

        def processed():
            status = _check(self.session.get(_graph(container_id), timeout=30, params={
                "access_token": token, "fields": "status_code,status",
            })).json()
            if status.get("status_code") == "ERROR":
                raise PublishError(f"Instagram rejected the video: {status.get('status', '')}")
            return status.get("status_code") == "FINISHED"

        self.wait(processed, "Instagram video")
        media_id = _check(self.session.post(_graph(f"{settings.INSTAGRAM_USER_ID}/media_publish"), timeout=60, data={
            "access_token": token, "creation_id": container_id,
        })).json()["id"]
        permalink = _check(self.session.get(_graph(media_id), timeout=30, params={
            "access_token": token, "fields": "permalink",
        })).json().get("permalink", "")
        return PublishResult(str(media_id), permalink or f"https://www.instagram.com/reel/{media_id}/")


class TikTokPublisher(_Polling):
    """TikTok Content Posting API, direct post with chunked file upload."""

    platform = "tiktok"
    needs_mp4 = True
    social = True
    api = "https://open.tiktokapis.com/v2"

    @staticmethod
    def is_configured():
        return bool(settings.TIKTOK_CLIENT_KEY and settings.TIKTOK_CLIENT_SECRET and (
            settings.TIKTOK_REFRESH_TOKEN or PlatformToken.objects.filter(platform="tiktok").exists()
        ))

    def access_token(self):
        """TikTok access tokens last 24 h and refresh tokens rotate, so both are kept in the database."""
        row = PlatformToken.objects.filter(platform="tiktok").first()
        if row and row.access_token and row.expires_at and row.expires_at > timezone.now() + timedelta(minutes=10):
            return row.access_token
        refresh = row.refresh_token if row else settings.TIKTOK_REFRESH_TOKEN
        data = _check(self.session.post(f"{self.api}/oauth/token/", timeout=30, data={
            "client_key": settings.TIKTOK_CLIENT_KEY, "client_secret": settings.TIKTOK_CLIENT_SECRET,
            "grant_type": "refresh_token", "refresh_token": refresh,
        })).json()
        if "access_token" not in data:
            raise PublishError(f"TikTok token refresh failed: {data}")
        PlatformToken.objects.update_or_create(platform="tiktok", defaults={
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token", refresh),
            "expires_at": timezone.now() + timedelta(seconds=int(data.get("expires_in", 86400))),
        })
        return data["access_token"]

    def _api(self, path, token, payload):
        body = _check(self.session.post(f"{self.api}/{path}", json=payload, timeout=60, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
        })).json()
        error = body.get("error", {})
        if error.get("code") not in (None, "ok"):
            raise PublishError(f"TikTok {path}: {error.get('code')} {error.get('message', '')}")
        return body.get("data", {})

    @staticmethod
    def chunks(size):
        """TikTok rules: chunks of 5-64 MB; the last chunk takes the remainder; files under 5 MB go whole."""
        if size <= 64 * 1024 * 1024:
            return size, 1
        return 10 * 1024 * 1024, size // (10 * 1024 * 1024)

    def publish(self, lesson, file, size):
        token = self.access_token()
        creator = self._api("post/publish/creator_info/query/", token, {})
        options = creator.get("privacy_level_options", [])
        privacy = settings.TIKTOK_PRIVACY if settings.TIKTOK_PRIVACY in options else (options or ["SELF_ONLY"])[0]
        chunk_size, count = self.chunks(size)
        init = self._api("post/publish/video/init/", token, {
            "post_info": {"title": social_caption(lesson), "privacy_level": privacy,
                          "disable_duet": False, "disable_stitch": False, "disable_comment": False},
            "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk_size,
                            "total_chunk_count": count},
        })
        for index in range(count):
            start = index * chunk_size
            end = size if index == count - 1 else start + chunk_size
            file.seek(start)
            _check(self.session.put(init["upload_url"], data=file.read(end - start), timeout=600, headers={
                "Content-Type": "video/mp4", "Content-Range": f"bytes {start}-{end - 1}/{size}",
            }))
        result = {}

        def published():
            status = self._api("post/publish/status/fetch/", token, {"publish_id": init["publish_id"]})
            if status.get("status") == "FAILED":
                raise PublishError(f"TikTok rejected the video: {status.get('fail_reason', '')}")
            result.update(status)
            return status.get("status") == "PUBLISH_COMPLETE"

        self.wait(published, "TikTok video")
        post_ids = result.get("publicaly_available_post_id") or []  # field name as spelled by TikTok
        username = creator.get("creator_username", "")
        if post_ids and username:
            return PublishResult(str(post_ids[0]), f"https://www.tiktok.com/@{username}/video/{post_ids[0]}")
        # Private (SELF_ONLY) posts have no public id until the app passes TikTok's audit.
        return PublishResult(init["publish_id"], f"https://www.tiktok.com/@{username}" if username else "")


class DailymotionPublisher(_Polling):
    """Dailymotion, with a private API key. Videos are marked as made for kids in the 'school' channel."""

    platform = "dailymotion"
    needs_mp4 = False
    social = False

    @staticmethod
    def is_configured():
        return bool(settings.DAILYMOTION_CLIENT_ID and settings.DAILYMOTION_CLIENT_SECRET and settings.DAILYMOTION_CHANNEL_ID)

    def publish(self, lesson, file, size):
        base = settings.DAILYMOTION_API_URL.rstrip("/")
        token = _check(self.session.post(settings.DAILYMOTION_TOKEN_URL, timeout=30, data={
            "grant_type": "client_credentials", "client_id": settings.DAILYMOTION_CLIENT_ID,
            "client_secret": settings.DAILYMOTION_CLIENT_SECRET, "scope": "manage_videos",
        })).json()["access_token"]
        auth = {"Authorization": f"Bearer {token}"}
        upload_url = _check(self.session.get(f"{base}/file/upload", headers=auth, timeout=30)).json()["upload_url"]
        name = lesson.video_file.name.rsplit("/", 1)[-1]
        uploaded = _check(self.session.post(upload_url, files={"file": (name, file)}, timeout=6 * 3600)).json()["url"]
        video_id = _check(self.session.post(f"{base}/user/{settings.DAILYMOTION_CHANNEL_ID}/videos", headers=auth, timeout=60, data={
            "url": uploaded, "title": video_title(lesson), "description": video_description(lesson)[:3000],
            "channel": "school", "is_created_for_kids": "true", "published": "true",
            "tags": f"education,Pakistan,{lesson.course.subject}",
        })).json()["id"]
        return PublishResult(video_id, f"https://www.dailymotion.com/video/{video_id}")
