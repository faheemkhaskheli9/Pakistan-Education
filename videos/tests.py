import json
import tempfile
from datetime import timedelta
from unittest import mock

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from courses.models import Course, Enrollment, Lesson
from earnings.models import SponsorFund, TeacherEarning

from .models import VideoPublication
from .publishers import ArchiveOrgPublisher, PublishResult, S3BackupPublisher, VimeoPublisher, YouTubePublisher
from .services import approve_and_publish, playback_options, process_due, publish_one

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
        self.lesson = Lesson.objects.create(course=self.course, title="پودے", video_status=Lesson.VideoStatus.PENDING)
        self.lesson.video_file.save("lecture.webm", ContentFile(b"0123456789" * 3))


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
