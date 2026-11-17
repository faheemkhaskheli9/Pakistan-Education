import shutil
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import skipUnless

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.testing import login_staff

from .models import Credential, PoliceCertificate, TeacherProfile
from .testing import verify_teacher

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
            "legal_name": "Ayesha Khan", "cnic": cnic, "gender": "male", "years_experience": 3, "bio": "Teacher",
            "accept_agreement": "on",
            "police-document": SimpleUploadedFile("police.pdf", b"%PDF-1.4 police", "application/pdf"),
            "police-issued_on": timezone.localdate().isoformat(),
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
        login_staff(self.client, reviewer)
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
        verify_teacher(self.teacher)
        self.assertTrue(User.objects.get(pk=self.teacher.pk).is_verified_teacher)

    def test_police_certificate_gender_and_agreement_required(self):
        self.post(**{"police-document": "", "accept_agreement": ""})
        missing = [str(m) for m in TeacherProfile.objects.get(user=self.teacher).missing_items()]
        self.assertIn("Police character certificate", missing)
        self.assertIn("Accept the teacher agreement and code of conduct", missing)
        self.post()
        missing = [str(m) for m in TeacherProfile.objects.get(user=self.teacher).missing_items()]
        self.assertNotIn("Police character certificate", missing)
        self.assertNotIn("Gender", missing)

    def test_old_police_certificate_rejected(self):
        old = (timezone.localdate() - timedelta(days=800)).isoformat()
        response = self.post(**{"police-issued_on": old})
        self.assertContains(response, "older than 2 years")
        self.assertFalse(PoliceCertificate.objects.exists())

    def test_gender_must_match_cnic(self):
        response = self.post(gender="female")  # CNIC ends in 1: male
        self.assertContains(response, "does not match the CNIC")
        self.assertFalse(TeacherProfile.objects.filter(gender="female").exists())

    def test_reviewer_approval_accepts_certificate_and_renewal(self):
        self.post()
        profile = TeacherProfile.objects.get(user=self.teacher)
        profile.status, profile.intro_video_seconds = TeacherProfile.Status.SUBMITTED, 400
        profile.save()
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        self.client.post(reverse("admin:teachers_teacherprofile_changelist"),
                         {"action": "approve", "_selected_action": [profile.pk]})
        self.assertTrue(User.objects.get(pk=self.teacher.pk).is_verified_teacher)
        # Renewal: upload a newer certificate, the old one keeps the teacher verified until it is accepted.
        self.client.force_login(self.teacher)
        self.client.post(reverse("teacher_police_certificate"), {
            "police-document": SimpleUploadedFile("p2.pdf", b"%PDF-1.4 new", "application/pdf"),
            "police-issued_on": timezone.localdate().isoformat(),
        })
        self.assertEqual(profile.police_certificates.filter(status="pending").count(), 1)
        self.assertTrue(User.objects.get(pk=self.teacher.pk).is_verified_teacher)

    def test_suspension_hides_courses_and_cancels_uploads(self):
        from courses.models import Course, Lesson
        from videos.models import VideoPublication

        from .services import lift_suspension, suspend

        profile = verify_teacher(self.teacher)
        course = Course.objects.create(teacher=self.teacher, title="C", subject="math", level="middle", is_published=True)
        lesson = Lesson.objects.create(course=course, title="L")
        VideoPublication.objects.create(lesson=lesson, platform="youtube", source_file="x.webm")
        self.assertTrue(suspend(profile, "serious report"))
        course.refresh_from_db()
        self.assertFalse(course.is_published)
        self.assertEqual(VideoPublication.objects.get().status, VideoPublication.Status.CANCELLED)
        self.assertFalse(User.objects.get(pk=self.teacher.pk).is_verified_teacher)
        self.assertTrue(lift_suspension(profile))
        self.assertTrue(User.objects.get(pk=self.teacher.pk).is_verified_teacher)

    def test_certificate_swapped_after_submission_is_not_accepted(self):
        self.post()
        profile = TeacherProfile.objects.get(user=self.teacher)
        profile.status, profile.submitted_at = TeacherProfile.Status.SUBMITTED, timezone.now()
        profile.save()
        # The renewal endpoint is closed until the teacher is verified.
        response = self.client.post(reverse("teacher_police_certificate"), {
            "police-document": SimpleUploadedFile("junk.pdf", b"%PDF junk", "application/pdf"),
            "police-issued_on": timezone.localdate().isoformat(),
        })
        self.assertEqual(response.status_code, 403)
        PoliceCertificate.objects.filter(profile=profile).update(uploaded_at=timezone.now() + timedelta(minutes=5))
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        self.client.post(reverse("admin:teachers_teacherprofile_changelist"),
                         {"action": "approve", "_selected_action": [profile.pk]})
        self.assertFalse(PoliceCertificate.objects.filter(status="accepted").exists())
        self.assertFalse(User.objects.get(pk=self.teacher.pk).is_verified_teacher)

    def test_onboarding_saves_without_certificate_but_checks_lone_date(self):
        page = self.client.get(reverse("teacher_onboarding")).content.decode()
        self.assertNotRegex(page, r'name="police-document"[^>]*required')
        self.assertNotRegex(page, r'name="police-issued_on"[^>]*required')
        response = self.post(**{"police-document": "", "police-issued_on": "2099-01-01"})
        self.assertContains(response, "cannot be in the future")

    def test_admin_status_read_only_and_no_certificate_add(self):
        profile = verify_teacher(self.teacher)
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        page = self.client.get(reverse("admin:teachers_teacherprofile_change", args=[profile.pk])).content.decode()
        self.assertNotIn('name="status"', page)
        self.assertEqual(self.client.get(reverse("admin:teachers_policecertificate_add")).status_code, 403)

    def test_gender_migration_from_cnic(self):
        from importlib import import_module

        from django.apps import apps

        TeacherProfile.objects.create(user=self.teacher, legal_name="A", cnic="35202-1234567-2")
        import_module("teachers.migrations.0005_teacher_gender_from_cnic").gender_from_cnic(apps, None)
        self.assertEqual(TeacherProfile.objects.get().gender, "female")


class EncryptionTests(OnboardingTests):
    """CNIC numbers and identity documents are encrypted at rest."""

    def test_cnic_and_documents_encrypted_at_rest(self):
        from django.db import connection

        from config.crypto import FILE_MAGIC

        self.post()
        profile = TeacherProfile.objects.get(user=self.teacher)
        with connection.cursor() as cursor:
            cursor.execute("SELECT cnic FROM teachers_teacherprofile WHERE id = %s", [profile.pk])
            raw = cursor.fetchone()[0]
        self.assertTrue(raw.startswith("enc1:"))
        self.assertNotIn("1234567", raw)
        self.assertEqual(profile.cnic, "35202-1234567-1")
        self.assertEqual(len(profile.cnic_hash), 64)
        for field in (profile.cnic_front, profile.police_certificates.get().document, profile.credentials.get().document):
            with open(field.path, "rb") as f:
                self.assertTrue(f.read().startswith(FILE_MAGIC))
        response = self.client.get(profile.cnic_front.url)
        self.assertEqual(b"".join(response.streaming_content), PNG)

    def test_duplicate_cnic_rejected(self):
        other = User.objects.create_user("o", password="pw123456", role=User.Role.TEACHER)
        TeacherProfile.objects.create(user=other, legal_name="O", cnic="35202-1234567-1")
        response = self.post()
        self.assertContains(response, "already registered")
        self.assertFalse(TeacherProfile.objects.filter(user=self.teacher, cnic__isnull=False).exists())

    def test_admin_finds_teacher_by_cnic(self):
        self.post()
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        url = reverse("admin:teachers_teacherprofile_changelist")
        self.assertContains(self.client.get(url, {"q": "3520212345671"}), "Ayesha Khan")
        self.assertNotContains(self.client.get(url, {"q": "3520212345679"}), "Ayesha Khan")
        page = self.client.get(url).content.decode()
        self.assertNotIn("35202-1234567-1", page)  # masked in the list

    def test_old_plain_files_readable_then_encrypted_and_keys_rotated(self):
        from cryptography.fernet import Fernet
        from django.core.management import call_command

        from config.crypto import FILE_MAGIC

        profile = TeacherProfile.objects.create(user=self.teacher, legal_name="A", cnic="35202-1234567-2")
        path = Path(self.private.name) / "teachers" / str(self.teacher.pk) / "old.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(PNG)  # saved before encryption
        TeacherProfile.objects.filter(pk=profile.pk).update(cnic_front=f"teachers/{self.teacher.pk}/old.png")
        url = f"/private/teachers/{self.teacher.pk}/old.png"
        self.assertEqual(b"".join(self.client.get(url).streaming_content), PNG)

        old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        with override_settings(ENCRYPTION_KEYS=[old_key]):
            call_command("encrypt_private_data", stdout=open("/dev/null", "w"))
            self.assertTrue(path.read_bytes().startswith(FILE_MAGIC))
            first = path.read_bytes()
        with override_settings(ENCRYPTION_KEYS=[new_key, old_key]):
            call_command("encrypt_private_data", stdout=open("/dev/null", "w"))
        with override_settings(ENCRYPTION_KEYS=[new_key]):
            self.assertNotEqual(path.read_bytes(), first)
            self.assertEqual(b"".join(self.client.get(url).streaming_content), PNG)
            self.assertEqual(TeacherProfile.objects.get(pk=profile.pk).cnic, "35202-1234567-2")


class AppealTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER)
        self.profile = verify_teacher(self.teacher)
        self.decider = User.objects.create_user("r1", password="pw123456", is_staff=True, is_superuser=True)
        self.other = User.objects.create_user("r2", password="pw123456", is_staff=True, is_superuser=True)

    def appeal(self):
        self.client.force_login(self.teacher)
        return self.client.post(reverse("teacher_appeal"), {"appeal-text": "The report was a misunderstanding."})

    def decide(self, reviewer, action, **fields):
        from .models import Appeal

        appeal = Appeal.objects.get()
        Appeal.objects.filter(pk=appeal.pk).update(**fields)
        login_staff(self.client, reviewer)
        self.client.post(reverse("admin:teachers_appeal_changelist"), {"action": action, "_selected_action": [appeal.pk]})
        appeal.refresh_from_db()
        self.profile.refresh_from_db()
        return appeal

    def test_suspended_teacher_appeals_once_and_other_reviewer_lifts(self):
        from .services import suspend

        suspend(self.profile, "Suspended by reviewer", by=self.decider, manual=True)
        self.assertEqual(self.appeal().status_code, 302)
        self.assertEqual(self.appeal().status_code, 403)  # one appeal per decision
        appeal = self.decide(self.decider, "grant")
        self.assertEqual(appeal.status, "pending")  # the original reviewer cannot decide
        appeal = self.decide(self.other, "grant")
        self.assertEqual((appeal.status, appeal.decided_by), ("granted", self.other))
        self.assertEqual(self.profile.status, TeacherProfile.Status.APPROVED)

    def test_open_safeguarding_case_blocks_grant(self):
        from messaging.models import Conversation, Message, SafeguardingCase

        from .services import suspend

        student = User.objects.create_user("s", password="pw123456")
        message = Message.objects.create(conversation=Conversation.objects.create(teacher=self.teacher, student=student),
                                         sender=self.teacher, text="x")
        SafeguardingCase.objects.create(message=message, reported_by=student, reported_user=self.teacher, teacher_suspended=True)
        suspend(self.profile, "Serious report")
        self.appeal()
        self.assertEqual(self.decide(self.other, "grant").status, "pending")
        self.assertEqual(self.profile.status, TeacherProfile.Status.SUSPENDED)

    def test_rejected_teacher_appeal_denied_needs_note_or_granted_back_to_review(self):
        TeacherProfile.objects.filter(pk=self.profile.pk).update(
            status=TeacherProfile.Status.REJECTED, reviewed_at=timezone.now(), reviewed_by=self.decider,
        )
        self.appeal()
        self.assertEqual(self.decide(self.other, "deny").status, "pending")  # note required
        appeal = self.decide(self.other, "deny", decision_note="Documents are not readable.")
        self.assertEqual(appeal.status, "denied")
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("teacher_onboarding")), "Documents are not readable.")

        from .models import Appeal

        Appeal.objects.update(status="pending", decided_at=None, decided_by=None)
        self.assertEqual(self.decide(self.other, "grant").status, "granted")
        self.assertEqual(self.profile.status, TeacherProfile.Status.SUBMITTED)

    @override_settings(APPEAL_WINDOW_DAYS=30)
    def test_no_appeal_after_window_or_when_approved(self):
        self.assertEqual(self.appeal().status_code, 403)
        TeacherProfile.objects.filter(pk=self.profile.pk).update(
            status=TeacherProfile.Status.REJECTED, reviewed_at=timezone.now() - timedelta(days=31),
        )
        self.assertEqual(self.appeal().status_code, 403)
