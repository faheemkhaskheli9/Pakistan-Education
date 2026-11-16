import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from .models import Credential, TeacherProfile

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


def make_video(seconds):
    path = Path(tempfile.mkdtemp()) / "intro.webm"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=size=32x32:rate=1:duration={seconds}",
         "-c:v", "libvpx", "-b:v", "1k", str(path)],
        check=True,
    )
    return path.read_bytes()


class OnboardingTests(TestCase):
    def setUp(self):
        self.private = tempfile.TemporaryDirectory()
        self.addCleanup(self.private.cleanup)
        override = override_settings(PRIVATE_MEDIA_ROOT=self.private.name, LANGUAGE_CODE="en")
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER)
        self.client.force_login(self.teacher)

    def post(self, video=None, seconds="", cnic="35202 1234567 1", **extra):
        data = {
            "legal_name": "Ayesha Khan", "cnic": cnic, "years_experience": 3, "bio": "Teacher",
            "cnic_front": SimpleUploadedFile("front.png", PNG, "image/png"),
            "cnic_back": SimpleUploadedFile("back.png", PNG, "image/png"),
            "intro_video_seconds": seconds,
            "credentials-TOTAL_FORMS": 1, "credentials-INITIAL_FORMS": 0,
            "credentials-0-kind": "bachelors", "credentials-0-title": "BSc Mathematics",
            "credentials-0-institution": "University of Sindh", "credentials-0-year": 2015,
            "credentials-0-document": SimpleUploadedFile("degree.pdf", b"%PDF-1.4 test", "application/pdf"),
            **extra,
        }
        if video is not None:
            data["intro_video"] = video
        return self.client.post(reverse("teacher_onboarding"), data)

    def test_documents_are_private(self):
        self.post()
        profile = TeacherProfile.objects.get(user=self.teacher)
        self.assertEqual(profile.cnic, "35202-1234567-1")
        url = profile.cnic_front.url
        self.assertTrue(url.startswith("/private/teachers/"))
        self.assertEqual(self.client.get(url).status_code, 200)
        other = User.objects.create_user("o", password="pw123456", role=User.Role.TEACHER)
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)  # to login
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        self.client.force_login(reviewer)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_path_traversal_blocked(self):
        self.assertIn(self.client.get("/private/teachers/1/../../etc/passwd").status_code, (403, 404))

    def test_invalid_cnic(self):
        self.post(cnic="12345")
        self.assertFalse(TeacherProfile.objects.filter(cnic__isnull=False).exists())

    def test_cannot_submit_until_complete(self):
        self.post()
        self.client.post(reverse("teacher_onboarding_submit"))
        profile = TeacherProfile.objects.get(user=self.teacher)
        self.assertEqual(profile.status, TeacherProfile.Status.DRAFT)
        self.assertIn("Introduction video", [str(m) for m in profile.missing_items()])

    def test_browser_reported_length_used_without_ffprobe(self):
        with override_settings():
            from unittest import mock
            with mock.patch("teachers.forms.probe_duration", return_value=None), mock.patch("shutil.which", return_value=None):
                self.post(video=SimpleUploadedFile("intro.webm", b"x" * 10, "video/webm"), seconds="120")
                self.assertFalse(TeacherProfile.objects.get(user=self.teacher).intro_video)
                self.post(video=SimpleUploadedFile("intro.webm", b"x" * 10, "video/webm"), seconds="420")
        profile = TeacherProfile.objects.get(user=self.teacher)
        self.assertEqual(profile.intro_video_seconds, 420)
        self.assertEqual(profile.missing_items(), [])
        self.client.post(reverse("teacher_onboarding_submit"))
        profile.refresh_from_db()
        self.assertEqual(profile.status, TeacherProfile.Status.SUBMITTED)
        self.assertFalse(profile.is_editable)

    @skipUnless(HAS_FFMPEG, "ffmpeg not installed")
    def test_server_measures_real_video_length(self):
        response = self.post(video=SimpleUploadedFile("intro.webm", make_video(60), "video/webm"), seconds="400")
        self.assertContains(response, "must be 5 to 10 minutes")  # server ignores the fake browser value
        self.post(video=SimpleUploadedFile("intro.webm", make_video(330), "video/webm"))
        self.assertEqual(TeacherProfile.objects.get(user=self.teacher).intro_video_seconds, 330)

    def test_submitted_profile_is_locked(self):
        profile = TeacherProfile.objects.create(user=self.teacher, legal_name="A", status=TeacherProfile.Status.SUBMITTED)
        self.post()
        profile.refresh_from_db()
        self.assertIsNone(profile.cnic)
        self.assertFalse(Credential.objects.exists())

    def test_verified_flag(self):
        self.assertFalse(self.teacher.is_verified_teacher)
        TeacherProfile.objects.create(user=self.teacher, legal_name="A", status=TeacherProfile.Status.APPROVED)
        self.teacher.refresh_from_db()
        self.assertTrue(User.objects.get(pk=self.teacher.pk).is_verified_teacher)
