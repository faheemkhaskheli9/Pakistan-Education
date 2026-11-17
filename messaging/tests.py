import base64
import hashlib
import hmac
import json
import tempfile
from datetime import datetime, timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import GuardianConsent, User
from accounts.testing import login_staff
from courses.models import Course, Enrollment, Lesson
from earnings.models import PayoutRequest, SponsorFund
from teachers.models import TeacherProfile
from teachers.testing import verify_teacher

from . import livekit
from .models import Call, Conversation, Message, SafeguardingCase
from .rules import FEMALE_ONLY, block_reason, call_block_reason, can_message

LIVEKIT = dict(LIVEKIT_URL="wss://lk.example.org", LIVEKIT_API_KEY="key", LIVEKIT_API_SECRET="s3cret",
               BACKUP_S3_BUCKET="bucket", BACKUP_S3_ENDPOINT_URL="https://r2.example", BACKUP_S3_REGION="auto",
               BACKUP_S3_ACCESS_KEY_ID="ak", BACKUP_S3_SECRET_ACCESS_KEY="sk", CALL_HOURS_START=0, CALL_HOURS_END=24)


class MessagingTestCase(TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        override = override_settings(PRIVATE_MEDIA_ROOT=private.name, LANGUAGE_CODE="en")
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER)
        self.profile = verify_teacher(self.teacher)
        self.student = User.objects.create_user("s", password="pw123456")
        self.consent = GuardianConsent.objects.create(
            student=self.student, guardian_name="Amina", relation="mother", guardian_phone="03001234567"
        )
        self.course = Course.objects.create(teacher=self.teacher, title="C", subject="math", level="middle", is_published=True)
        Enrollment.objects.create(student=self.student, course=self.course)

    def open_conversation(self, user=None):
        self.client.force_login(user or self.student)
        other = self.teacher if (user or self.student) == self.student else self.student
        response = self.client.get(reverse("start_conversation", args=[other.pk]))
        return Conversation.objects.get(), response


class ConversationTests(MessagingTestCase):
    def test_student_and_teacher_exchange_text_voice_video(self):
        conversation, _ = self.open_conversation()
        url = reverse("conversation", args=[conversation.pk])
        self.client.post(url, {"text": "Salam, I have a question"})
        self.client.post(url, {"media": SimpleUploadedFile("v.webm", b"voice", "audio/webm")})
        self.client.force_login(self.teacher)
        self.client.post(url, {"text": "Watch this", "media": SimpleUploadedFile("v.webm", b"video", "video/webm")})
        kinds = list(conversation.messages.values_list("kind", flat=True))
        self.assertEqual(kinds, ["text", "audio", "video"])
        page = self.client.get(url)
        self.assertContains(page, "<audio")
        self.assertContains(page, "recorded")
        media_url = conversation.messages.get(kind="audio").media.url
        self.assertTrue(media_url.startswith(f"/private/messages/{conversation.pk}/"))
        self.assertEqual(self.client.get(media_url).status_code, 200)

    def test_outsiders_cannot_read_messages_or_media(self):
        conversation, _ = self.open_conversation()
        self.client.post(reverse("conversation", args=[conversation.pk]),
                         {"media": SimpleUploadedFile("v.webm", b"voice", "audio/webm")})
        media_url = conversation.messages.get().media.url
        outsider = User.objects.create_user("x", password="pw123456")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse("conversation", args=[conversation.pk])).status_code, 403)
        self.assertEqual(self.client.get(media_url).status_code, 403)

    def test_unverified_teacher_cannot_message(self):
        self.profile.status = TeacherProfile.Status.SUBMITTED
        self.profile.save()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("start_conversation", args=[self.teacher.pk])).status_code, 403)

    def test_teacher_cannot_message_non_enrolled_child(self):
        stranger = User.objects.create_user("child", password="pw123456")
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("start_conversation", args=[stranger.pk])).status_code, 403)

    def test_report_message(self):
        conversation, _ = self.open_conversation(self.teacher)
        self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "hello"})
        message = Message.objects.get()
        self.client.force_login(self.student)
        self.client.post(reverse("report_message", args=[message.pk]), {"reason": "rude"})
        message.refresh_from_db()
        self.assertTrue(message.flagged)
        self.assertEqual((message.flag_reason, message.flagged_by), ("rude", self.student))

    def test_empty_message_rejected(self):
        conversation, _ = self.open_conversation()
        self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "  "})
        self.assertFalse(Message.objects.exists())


@override_settings(**LIVEKIT, CALL_RECORDING_PREFIX="call-recordings")
class CallTests(MessagingTestCase):
    def test_join_token_is_valid_livekit_jwt(self):
        token = livekit.join_token(self.student, "room-1")
        header, claims, signature = token.split(".")
        expected = hmac.new(b"s3cret", f"{header}.{claims}".encode(), hashlib.sha256).digest()
        self.assertEqual(base64.urlsafe_b64decode(signature + "=="), expected)
        data = json.loads(base64.urlsafe_b64decode(claims + "=="))
        self.assertEqual((data["iss"], data["sub"]), ("key", str(self.student.pk)))
        self.assertEqual(data["video"], {"room": "room-1", "roomJoin": True, "canPublish": True, "canSubscribe": True})

    def test_call_is_recorded_from_the_start(self):
        conversation, _ = self.open_conversation()
        with mock.patch("messaging.livekit.requests.post") as post:
            post.return_value = mock.Mock(status_code=200, json=lambda: {"name": "x"})
            response = self.client.post(reverse("start_call", args=[conversation.pk]), {"kind": "video"})
        call = Call.objects.get()
        self.assertRedirects(response, reverse("call", args=[call.pk]))
        url, kwargs = post.call_args.args[0], post.call_args.kwargs
        self.assertEqual(url, "https://lk.example.org/twirp/livekit.RoomService/CreateRoom")
        output = kwargs["json"]["egress"]["room"]["file_outputs"][0]
        self.assertEqual(output["file_type"], "MP4")
        self.assertEqual(output["filepath"], call.recording_path)
        self.assertTrue(call.recording_path.startswith(f"call-recordings/{conversation.pk}/"))
        self.assertEqual(output["s3"]["bucket"], "bucket")
        self.assertEqual(kwargs["json"]["max_participants"], 2)
        self.assertTrue(Message.objects.filter(kind="call", call=call).exists())

        page = self.client.get(reverse("call", args=[call.pk]))
        self.assertContains(page, "being recorded")
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("conversation", args=[conversation.pk])), "Join call")

        with mock.patch("messaging.livekit.requests.post") as post:
            post.return_value = mock.Mock(status_code=200, json=lambda: {})
            self.client.post(reverse("end_call", args=[call.pk]))
        call.refresh_from_db()
        self.assertIsNotNone(call.ended_at)
        self.assertIn("DeleteRoom", post.call_args.args[0])

    def test_audio_call_records_ogg(self):
        conversation, _ = self.open_conversation()
        with mock.patch("messaging.livekit.requests.post") as post:
            post.return_value = mock.Mock(status_code=200, json=lambda: {})
            self.client.post(reverse("start_call", args=[conversation.pk]), {"kind": "audio"})
        room = post.call_args.kwargs["json"]["egress"]["room"]
        self.assertTrue(room["audio_only"])
        self.assertEqual(room["file_outputs"][0]["file_type"], "OGG")

    def test_failed_room_creation_starts_no_call(self):
        conversation, _ = self.open_conversation()
        with mock.patch("messaging.livekit.requests.post") as post:
            post.return_value = mock.Mock(status_code=500, text="down")
            self.client.post(reverse("start_call", args=[conversation.pk]), {"kind": "audio"})
        self.assertFalse(Call.objects.exists())

    @override_settings(LIVEKIT_URL="")
    def test_calls_hidden_when_not_configured(self):
        conversation, _ = self.open_conversation()
        self.assertNotContains(self.client.get(reverse("conversation", args=[conversation.pk])), "Video call")
        self.assertEqual(self.client.post(reverse("start_call", args=[conversation.pk])).status_code, 403)

    def test_recording_link_for_reviewers_only(self):
        conversation, _ = self.open_conversation()
        call = Call.objects.create(conversation=conversation, started_by=self.student, kind="audio",
                                   room_name="r1", recording_path="call-recordings/1/r1.ogg")
        student_response = self.client.get(reverse("call_recording", args=[call.pk]))
        self.assertNotIn("r2.example", student_response.get("Location", ""))
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        response = self.client.get(reverse("call_recording", args=[call.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("r2.example", response["Location"])
        self.assertIn("call-recordings/1/r1.ogg", response["Location"])


class SafeguardingTests(MessagingTestCase):
    def test_child_needs_guardian_consent(self):
        self.consent.delete()
        self.student.refresh_from_db()
        self.client.force_login(self.student)
        response = self.client.get(reverse("start_conversation", args=[self.teacher.pk]))
        self.assertRedirects(response, reverse("guardian_consent"))
        self.assertFalse(Conversation.objects.exists())
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("start_conversation", args=[self.student.pk])).status_code, 403)

    def test_withdrawn_consent_blocks_existing_conversation(self):
        conversation, _ = self.open_conversation()
        self.consent.revoked_at = timezone.now()
        self.consent.save()
        self.client.force_login(self.teacher)
        url = reverse("conversation", args=[conversation.pk])
        self.assertEqual(self.client.post(url, {"text": "hi"}).status_code, 403)
        self.assertContains(self.client.get(url), "guardian must give consent")

    def test_adult_student_needs_no_consent(self):
        self.consent.delete()
        self.student.birth_year = 1995
        self.student.save()
        conversation, _ = self.open_conversation()
        self.assertTrue(can_message(self.teacher, User.objects.get(pk=self.student.pk)))

    def test_female_teachers_only(self):
        self.consent.female_teachers_only = True
        self.consent.save()
        self.assertTrue(can_message(self.teacher, User.objects.get(pk=self.student.pk)))
        self.profile.gender = "male"
        self.profile.save()
        self.assertEqual(block_reason(User.objects.get(pk=self.teacher.pk), User.objects.get(pk=self.student.pk)), FEMALE_ONLY)

    def test_expired_police_certificate_blocks_teacher(self):
        self.profile.police_certificates.update(issued_on=timezone.localdate() - timedelta(days=731))
        self.assertFalse(User.objects.get(pk=self.teacher.pk).is_verified_teacher)

    @override_settings(CALL_HOURS_START=8, CALL_HOURS_END=20)
    def test_calls_only_in_call_hours(self):
        night = timezone.make_aware(datetime(2026, 11, 17, 22, 0))
        day = timezone.make_aware(datetime(2026, 11, 17, 10, 0))
        self.assertIn("between 8:00 and 20:00", str(call_block_reason(self.teacher, self.student, now=night)))
        self.assertIsNone(call_block_reason(self.teacher, self.student, now=day))

    def report(self, severity, sender=None):
        conversation, _ = self.open_conversation(sender or self.teacher)
        self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "send me your photo"})
        message = Message.objects.latest("pk")
        self.client.force_login(self.student if (sender or self.teacher) == self.teacher else self.teacher)
        self.client.post(reverse("report_message", args=[message.pk]), {"reason": "photo", "severity": severity})
        return SafeguardingCase.objects.get(message=message)

    def test_serious_report_suspends_teacher_at_once(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        case = self.report("serious")
        self.assertTrue(case.teacher_suspended)
        self.assertEqual(case.reported_user, self.teacher)
        self.assertLess(case.review_due_at - case.opened_at, timedelta(hours=24, minutes=1))
        self.profile.refresh_from_db()
        self.course.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.SUSPENDED)
        self.assertFalse(self.course.is_published)
        teacher = User.objects.get(pk=self.teacher.pk)
        self.assertFalse(teacher.is_verified_teacher)
        self.client.force_login(teacher)
        conversation = Conversation.objects.get()
        self.assertEqual(self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "x"}).status_code, 403)
        self.client.post(reverse("earnings"), {"amount_pkr": 500, "method": "jazzcash", "account_number": "03001234567"})
        self.assertFalse(PayoutRequest.objects.exists())
        lesson = Lesson.objects.create(course=self.course, title="L")
        self.client.force_login(self.student)
        self.assertNotEqual(self.client.get(lesson.get_absolute_url()).status_code, 200)

    def test_normal_report_opens_case_without_suspension(self):
        case = self.report("normal")
        self.assertFalse(case.teacher_suspended)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.APPROVED)

    def test_report_about_student_never_suspends_teacher(self):
        case = self.report("serious", sender=self.student)
        self.assertEqual(case.reported_user, self.student)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.APPROVED)

    def test_cannot_report_own_message(self):
        conversation, _ = self.open_conversation()
        self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "hi"})
        message = Message.objects.get()
        self.assertEqual(self.client.post(reverse("report_message", args=[message.pk]), {"severity": "serious"}).status_code, 403)

    def test_reviewer_dismisses_case_and_lifts_suspension(self):
        case = self.report("serious")
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        self.client.post(reverse("admin:messaging_safeguardingcase_changelist"),
                         {"action": "dismiss", "_selected_action": [case.pk]})
        case.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual((case.status, case.handled_by), (SafeguardingCase.Status.DISMISSED, reviewer))
        self.assertEqual(self.profile.status, TeacherProfile.Status.APPROVED)

    def test_overdue_cases_flagged(self):
        case = self.report("normal")
        case.review_due_at = timezone.now() - timedelta(minutes=1)
        self.assertTrue(case.is_overdue)
