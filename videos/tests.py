import json
import shutil
import subprocess
import tempfile
from datetime import timedelta
from unittest import mock, skipUnless

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from courses.models import Course, Enrollment, Lesson
from earnings.models import SponsorFund, TeacherEarning

from teachers.testing import verify_teacher

from .models import PlatformToken, VideoPublication
from .publishers import ArchiveOrgPublisher, PublishResult, S3BackupPublisher, VimeoPublisher, YouTubePublisher
from .services import approve_and_publish, playback_options, process_due, publish_one, queue_publications
from .social import DailymotionPublisher, FacebookPublisher, InstagramPublisher, TikTokPublisher

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def make_webm():
    with tempfile.TemporaryDirectory() as tmp:
        path = f"{tmp}/v.webm"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=64x64:rate=5:duration=2",
                        "-c:v", "libvpx", path], check=True)
        return open(path, "rb").read()

CREDS = dict(
    YOUTUBE_CLIENT_ID="id", YOUTUBE_CLIENT_SECRET="secret", YOUTUBE_REFRESH_TOKEN="refresh",
    VIMEO_ACCESS_TOKEN="vimeo", ARCHIVE_ORG_ACCESS_KEY="a", ARCHIVE_ORG_SECRET_KEY="b", BACKUP_S3_BUCKET="bucket",
)
NO_CREDS = {k: "" for k in CREDS}


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


class FakeSession:
    """Records requests and replays scripted responses in order."""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def _request(self, method, url, **kwargs):
        data = kwargs.get("data")
        files = kwargs.get("files") or {}
        for name, value in files.items():
            content = value[1]
            kwargs.setdefault("file_bodies", {})[name] = content.read() if hasattr(content, "read") else content
        if hasattr(data, "read"):
            kwargs["body"] = data.read()
        elif isinstance(data, bytes):
            kwargs["body"] = data
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)

    def post(self, url, **kw):
        return self._request("POST", url, **kw)

    def put(self, url, **kw):
        return self._request("PUT", url, **kw)

    def patch(self, url, **kw):
        return self._request("PATCH", url, **kw)

    def get(self, url, **kw):
        return self._request("GET", url, **kw)


class VideoTestCase(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name, LANGUAGE_CODE="en", VIDEO_LESSON_REWARD_PKR=300)
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER, first_name="Ayesha")
        self.course = Course.objects.create(
            teacher=self.teacher, title="سائنس", subject="science", level="middle", language="ur", is_published=True
        )
        self.profile = verify_teacher(self.teacher)
        self.lesson = Lesson.objects.create(
            course=self.course, title="پودے", video_status=Lesson.VideoStatus.PENDING,
            own_content_confirmed=True, copyright_checked=True,
        )
        self.lesson.video_file.save("lecture.webm", ContentFile(b"0123456789" * 3))

    def enable_social(self):
        self.profile.consent_social_media = True
        self.profile.save()
        return self.profile


class ReviewAndQueueTests(VideoTestCase):
    @override_settings(**CREDS)
    def test_nothing_queued_before_manual_review(self):
        self.assertEqual(process_due(), [])
        self.assertFalse(VideoPublication.objects.exists())

    @override_settings(**CREDS)
    def test_approval_pays_and_queues_every_platform_once(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        approve_and_publish(self.lesson)
        approve_and_publish(self.lesson)
        self.assertEqual(TeacherEarning.objects.count(), 1)
        self.assertEqual(
            set(VideoPublication.objects.values_list("platform", flat=True)),
            {"youtube", "vimeo", "archive_org", "backup"},
        )
        self.assertEqual(VideoPublication.objects.count(), 4)

    @override_settings(**{**NO_CREDS, "VIMEO_ACCESS_TOKEN": "x"})
    def test_only_configured_platforms_queued(self):
        approve_and_publish(self.lesson)
        self.assertEqual(list(VideoPublication.objects.values_list("platform", flat=True)), ["vimeo"])


class WorkerTests(VideoTestCase):
    def setUp(self):
        super().setUp()
        with override_settings(**CREDS):
            approve_and_publish(self.lesson)

    def fake_publisher(self, result=None, error=None):
        publisher = mock.Mock()
        publisher.publish.side_effect = error
        publisher.publish.return_value = result
        return publisher

    def fake_platforms(self, fake):
        factory = mock.Mock(return_value=fake)
        factory.is_configured.return_value = True
        return mock.patch.dict("videos.services.PUBLISHERS", {p: factory for p in ("youtube", "vimeo", "archive_org", "backup")})

    @override_settings(**NO_CREDS)
    def test_missing_credentials_reported(self):
        pub = publish_one(VideoPublication.objects.get(platform="youtube"))
        self.assertEqual(pub.status, VideoPublication.Status.FAILED)
        self.assertIn("credentials are not set", pub.last_error)

    def test_success_and_playback_order(self):
        for platform, vid in (("vimeo", "222"), ("youtube", "abcdefghijk")):
            pub = VideoPublication.objects.get(platform=platform)
            publish_one(pub, self.fake_publisher(PublishResult(vid, f"https://{platform}/{vid}")))
        players = playback_options(self.lesson)
        self.assertEqual([p.platform for p in players], ["youtube", "vimeo"])
        self.assertEqual(players[0].embed_url, "https://www.youtube-nocookie.com/embed/abcdefghijk?rel=0")

        student = User.objects.create_user("s", password="pw123456")
        Enrollment.objects.create(student=student, course=self.course)
        self.client.force_login(student)
        page = self.client.get(self.lesson.get_absolute_url())
        self.assertContains(page, "youtube-nocookie.com/embed/abcdefghijk")
        self.assertContains(page, "https://vimeo/222")

    def test_failure_is_retried_with_backoff(self):
        pub = VideoPublication.objects.get(platform="youtube")
        publish_one(pub, self.fake_publisher(error=RuntimeError("quotaExceeded")))
        pub.refresh_from_db()
        self.assertEqual((pub.status, pub.attempts), (VideoPublication.Status.FAILED, 1))
        self.assertIn("quotaExceeded", pub.last_error)
        self.assertGreater(pub.next_attempt_at, timezone.now() + timedelta(minutes=4))

    def test_replaced_video_is_not_uploaded_without_new_review(self):
        self.lesson.video_file.save("new.webm", ContentFile(b"new"))
        self.lesson.video_status = Lesson.VideoStatus.PENDING
        self.lesson.save()
        publisher = self.fake_publisher(PublishResult("x", "https://x"))
        pub = publish_one(VideoPublication.objects.get(platform="youtube"), publisher)
        self.assertEqual(pub.status, VideoPublication.Status.CANCELLED)
        publisher.publish.assert_not_called()

    def test_process_due_claims_and_runs_queued(self):
        fake = self.fake_publisher(PublishResult("id", "https://x/id"))
        with self.fake_platforms(fake):
            done = process_due()
        self.assertEqual(len(done), 4)
        self.assertFalse(VideoPublication.objects.exclude(status=VideoPublication.Status.PUBLISHED).exists())
        self.assertEqual(process_due(), [])

    def test_stuck_uploads_are_recovered(self):
        VideoPublication.objects.update(status=VideoPublication.Status.UPLOADING, updated_at=timezone.now() - timedelta(hours=9))
        fake = self.fake_publisher(PublishResult("id", "https://x/id"))
        with self.fake_platforms(fake):
            self.assertEqual(len(process_due()), 4)


@override_settings(**CREDS, YOUTUBE_PRIVACY="public", YOUTUBE_MADE_FOR_KIDS=True, SITE_URL="https://example.org")
class PublisherTests(VideoTestCase):
    def setUp(self):
        super().setUp()
        self.lesson.video_status = Lesson.VideoStatus.APPROVED
        self.lesson.save()

    def run_publisher(self, publisher):
        with self.lesson.video_file.open("rb") as f:
            return publisher.publish(self.lesson, f, self.lesson.video_file.size)

    def test_youtube_resumable_upload(self):
        session = FakeSession(
            FakeResponse(body={"access_token": "tok"}),
            FakeResponse(headers={"Location": "https://upload.example/session"}),
            FakeResponse(body={"id": "abcdefghijk"}),
        )
        result = self.run_publisher(YouTubePublisher(session))
        self.assertEqual(result, PublishResult("abcdefghijk", "https://www.youtube.com/watch?v=abcdefghijk"))
        _, _, init = session.calls[1]
        meta = init["json"]
        self.assertTrue(meta["status"]["selfDeclaredMadeForKids"])
        self.assertEqual(meta["snippet"]["categoryId"], "27")
        self.assertEqual(meta["snippet"]["defaultAudioLanguage"], "ur")
        self.assertIn("https://example.org/courses/", meta["snippet"]["description"])
        self.assertEqual(init["headers"]["Authorization"], "Bearer tok")
        method, url, upload = session.calls[2]
        self.assertEqual((method, url, upload["body"]), ("PUT", "https://upload.example/session", b"0123456789" * 3))

    def test_youtube_error_raises(self):
        session = FakeSession(FakeResponse(body={"access_token": "tok"}), FakeResponse(403, {"error": "quotaExceeded"}))
        with self.assertRaisesMessage(Exception, "quotaExceeded"):
            self.run_publisher(YouTubePublisher(session))

    def test_vimeo_tus_upload_in_chunks(self):
        session = FakeSession(
            FakeResponse(body={"uri": "/videos/777", "link": "https://vimeo.com/777", "upload": {"upload_link": "https://tus/1"}}),
            FakeResponse(headers={"Upload-Offset": "20"}),
            FakeResponse(headers={"Upload-Offset": "30"}),
        )
        with mock.patch("videos.publishers.CHUNK_SIZE", 20):
            result = self.run_publisher(VimeoPublisher(session))
        self.assertEqual(result, PublishResult("777", "https://vimeo.com/777"))
        self.assertEqual([c[2]["headers"]["Upload-Offset"] for c in session.calls[1:]], ["0", "20"])

    def test_archive_org_encodes_urdu_metadata(self):
        session = FakeSession(FakeResponse())
        result = self.run_publisher(ArchiveOrgPublisher(session))
        self.assertTrue(result.url.startswith("https://archive.org/details/taleem-for-all-lesson-"))
        headers = session.calls[0][2]["headers"]
        self.assertTrue(headers["x-archive-meta-title"].startswith("uri(%D9%BE"))
        headers["x-archive-meta-title"].encode("ascii")
        self.assertEqual(result, self.run_publisher(ArchiveOrgPublisher(FakeSession(FakeResponse()))))

    def test_s3_backup(self):
        client = mock.Mock()
        result = self.run_publisher(S3BackupPublisher(client))
        bucket, key = client.upload_fileobj.call_args.args[1:3]
        self.assertEqual(bucket, "bucket")
        self.assertTrue(key.startswith(f"lesson-videos/course-{self.course.pk}/lesson-{self.lesson.pk}/lecture"))
        self.assertEqual(result.url, f"s3://bucket/{key}")


SOCIAL = dict(
    FACEBOOK_GRAPH_VERSION="v24.0", FACEBOOK_PAGE_ID="page1", FACEBOOK_PAGE_ACCESS_TOKEN="pagetok",
    INSTAGRAM_USER_ID="ig1", INSTAGRAM_ACCESS_TOKEN="",
    TIKTOK_CLIENT_KEY="ck", TIKTOK_CLIENT_SECRET="cs", TIKTOK_REFRESH_TOKEN="r1", TIKTOK_PRIVACY="PUBLIC_TO_EVERYONE",
    DAILYMOTION_CLIENT_ID="di", DAILYMOTION_CLIENT_SECRET="ds", DAILYMOTION_CHANNEL_ID="chan",
    DAILYMOTION_API_URL="https://dm.example/rest", DAILYMOTION_TOKEN_URL="https://dm.example/token",
    SOCIAL_PROCESSING_TIMEOUT=60,
)


@override_settings(**NO_CREDS, **SOCIAL)
class SocialQueueTests(VideoTestCase):
    def test_social_platforms_need_teacher_consent(self):
        approve_and_publish(self.lesson)
        self.assertEqual(set(VideoPublication.objects.values_list("platform", flat=True)), {"dailymotion"})

        self.enable_social()
        self.lesson.refresh_from_db()
        queue_publications(self.lesson)
        self.assertEqual(
            set(VideoPublication.objects.values_list("platform", flat=True)),
            {"dailymotion", "facebook", "instagram", "tiktok"},
        )

    def test_withdrawn_consent_cancels_pending_uploads(self):
        profile = self.enable_social()
        approve_and_publish(self.lesson)
        profile.consent_social_media = False
        profile.save()
        publisher = mock.Mock()
        pub = publish_one(VideoPublication.objects.get(platform="tiktok"), publisher)
        self.assertEqual(pub.status, VideoPublication.Status.CANCELLED)
        publisher.publish.assert_not_called()

    def test_social_copies_not_shown_to_children(self):
        self.enable_social()
        approve_and_publish(self.lesson)
        for pub in VideoPublication.objects.all():
            publish_one(pub, mock.Mock(**{"publish.return_value": PublishResult("1", f"https://{pub.platform}.example/1")}))
        self.assertEqual([p.platform for p in playback_options(self.lesson)], ["dailymotion"])

    @skipUnless(HAS_FFMPEG, "ffmpeg not installed")
    def test_webm_converted_to_mp4_for_social(self):
        self.enable_social()
        self.lesson.video_file.save("rec.webm", ContentFile(make_webm()))
        approve_and_publish(self.lesson)
        received = {}

        def capture(lesson, file, size):
            received["head"], received["size"] = file.read(12), size
            return PublishResult("1", "https://x")

        publish_one(VideoPublication.objects.get(platform="instagram"), mock.Mock(needs_mp4=True, **{"publish.side_effect": capture}))
        self.assertEqual(received["head"][4:8], b"ftyp")  # MP4 container


@override_settings(**SOCIAL, SITE_URL="https://example.org")
class SocialPublisherTests(VideoTestCase):
    def setUp(self):
        super().setUp()
        self.lesson.video_status = Lesson.VideoStatus.APPROVED
        self.lesson.save()

    def run_publisher(self, publisher):
        with self.lesson.video_file.open("rb") as f:
            return publisher.publish(self.lesson, f, self.lesson.video_file.size)

    def test_facebook_chunked_upload(self):
        session = FakeSession(
            FakeResponse(body={"upload_session_id": "s1", "video_id": "v9", "start_offset": "0", "end_offset": "20"}),
            FakeResponse(body={"start_offset": "20", "end_offset": "30"}),
            FakeResponse(body={"start_offset": "30", "end_offset": "30"}),
            FakeResponse(body={"success": True}),
        )
        result = self.run_publisher(FacebookPublisher(session))
        self.assertEqual(result, PublishResult("v9", "https://www.facebook.com/page1/videos/v9/"))
        phases = [c[2]["data"]["upload_phase"] for c in session.calls]
        self.assertEqual(phases, ["start", "transfer", "transfer", "finish"])
        self.assertEqual(session.calls[1][2]["file_bodies"]["video_file_chunk"], b"0123456789" * 2)
        self.assertIn("#education", session.calls[3][2]["data"]["description"])
        self.assertIn("graph-video.facebook.com/v24.0/page1/videos", session.calls[0][1])

    def test_instagram_reel_waits_for_processing(self):
        session = FakeSession(
            FakeResponse(body={"id": "c1", "uri": "https://rupload.facebook.com/ig-api-upload/v24.0/c1"}),
            FakeResponse(body={"success": True}),
            FakeResponse(body={"status_code": "IN_PROGRESS"}),
            FakeResponse(body={"status_code": "FINISHED"}),
            FakeResponse(body={"id": "m5"}),
            FakeResponse(body={"permalink": "https://www.instagram.com/reel/abc/"}),
        )
        sleeps = []
        result = self.run_publisher(InstagramPublisher(session, sleep=sleeps.append))
        self.assertEqual(result, PublishResult("m5", "https://www.instagram.com/reel/abc/"))
        self.assertEqual(session.calls[0][2]["data"]["media_type"], "REELS")
        upload = session.calls[1][2]
        self.assertEqual(upload["headers"]["Authorization"], "OAuth pagetok")
        self.assertEqual(upload["body"], b"0123456789" * 3)
        self.assertEqual(len(sleeps), 1)

    def test_instagram_error_raises(self):
        session = FakeSession(
            FakeResponse(body={"id": "c1", "uri": "https://rupload/c1"}), FakeResponse(),
            FakeResponse(body={"status_code": "ERROR", "status": "unsupported aspect ratio"}),
        )
        with self.assertRaisesMessage(Exception, "unsupported aspect ratio"):
            self.run_publisher(InstagramPublisher(session, sleep=lambda s: None))

    def test_tiktok_direct_post_and_token_rotation(self):
        session = FakeSession(
            FakeResponse(body={"access_token": "a1", "refresh_token": "r2", "expires_in": 86400}),
            FakeResponse(body={"data": {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"],
                                        "creator_username": "taleem"}, "error": {"code": "ok"}}),
            FakeResponse(body={"data": {"publish_id": "p1", "upload_url": "https://up.tiktok/1"}, "error": {"code": "ok"}}),
            FakeResponse(status=201),
            FakeResponse(body={"data": {"status": "PROCESSING_UPLOAD"}, "error": {"code": "ok"}}),
            FakeResponse(body={"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7123]},
                               "error": {"code": "ok"}}),
        )
        result = self.run_publisher(TikTokPublisher(session, sleep=lambda s: None))
        self.assertEqual(result, PublishResult("7123", "https://www.tiktok.com/@taleem/video/7123"))
        token = PlatformToken.objects.get(platform="tiktok")
        self.assertEqual((token.access_token, token.refresh_token), ("a1", "r2"))
        init = session.calls[2][2]["json"]
        self.assertEqual(init["post_info"]["privacy_level"], "PUBLIC_TO_EVERYONE")
        self.assertEqual(init["source_info"], {"source": "FILE_UPLOAD", "video_size": 30, "chunk_size": 30, "total_chunk_count": 1})
        self.assertEqual(session.calls[3][2]["headers"]["Content-Range"], "bytes 0-29/30")
        # The stored, still-valid access token is reused next time.
        self.assertEqual(TikTokPublisher(FakeSession()).access_token(), "a1")

    def test_tiktok_chunk_rules(self):
        mb = 1024 * 1024
        self.assertEqual(TikTokPublisher.chunks(3 * mb), (3 * mb, 1))
        self.assertEqual(TikTokPublisher.chunks(105 * mb), (10 * mb, 10))  # last chunk carries the remaining 15 MB

    def test_tiktok_api_error(self):
        PlatformToken.objects.create(platform="tiktok", access_token="a", refresh_token="r",
                                     expires_at=timezone.now() + timedelta(hours=5))
        session = FakeSession(FakeResponse(body={"data": {}, "error": {"code": "spam_risk_too_many_posts", "message": "slow down"}}))
        with self.assertRaisesMessage(Exception, "spam_risk_too_many_posts"):
            self.run_publisher(TikTokPublisher(session))

    def test_dailymotion_upload_marked_for_kids(self):
        session = FakeSession(
            FakeResponse(body={"access_token": "dt"}),
            FakeResponse(body={"upload_url": "https://upload.dm/1"}),
            FakeResponse(body={"url": "https://upload.dm/file/1"}),
            FakeResponse(body={"id": "x8abc"}),
        )
        result = self.run_publisher(DailymotionPublisher(session))
        self.assertEqual(result, PublishResult("x8abc", "https://www.dailymotion.com/video/x8abc"))
        create = session.calls[3]
        self.assertEqual(create[1], "https://dm.example/rest/user/chan/videos")
        self.assertEqual((create[2]["data"]["is_created_for_kids"], create[2]["data"]["channel"]), ("true", "school"))


@override_settings(**CREDS)
class SuspendedTeacherPublishingTests(VideoTestCase):
    def test_no_upload_for_suspended_teacher(self):
        from teachers.services import suspend

        approve_and_publish(self.lesson)
        uploading = VideoPublication.objects.get(platform="youtube")
        uploading.status = VideoPublication.Status.UPLOADING
        uploading.save()
        suspend(self.profile, "serious report")
        self.assertFalse(VideoPublication.objects.exclude(status=VideoPublication.Status.CANCELLED).exists())
        # Even if an admin re-queues it, the worker refuses.
        VideoPublication.objects.update(status=VideoPublication.Status.QUEUED)
        publisher = mock.Mock()
        self.assertEqual(publish_one(uploading, publisher).status, VideoPublication.Status.CANCELLED)
        publisher.publish.assert_not_called()
