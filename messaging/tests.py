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
            student=self.student, guardian_name="Amina", relation="mother", guardian_phone="03001234567",
            status=GuardianConsent.Status.CONFIRMED,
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


@override_settings(**LIVEKIT)
class ReviewFindingTests(MessagingTestCase):
    """Regression tests for the adversarial review."""

    def setUp(self):
        super().setUp()
        self.reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        patcher = mock.patch("messaging.livekit.requests.post",
                             return_value=mock.Mock(status_code=200, json=lambda: {}))
        self.livekit_post = patcher.start()
        self.addCleanup(patcher.stop)

    def live_call(self, student=None):
        student = student or self.student
        conversation, _ = Conversation.objects.get_or_create(teacher=self.teacher, student=student)
        return Call.objects.create(conversation=conversation, started_by=student, kind="audio",
                                   room_name=f"r{student.pk}", recording_path="x.ogg")

    def serious_report(self, text="photo"):
        conversation, _ = Conversation.objects.get_or_create(teacher=self.teacher, student=self.student)
        message = Message.objects.create(conversation=conversation, sender=self.teacher, text=text)
        self.client.force_login(self.student)
        self.client.post(reverse("report_message", args=[message.pk]), {"severity": "serious", "reason": "x" * 300})
        return SafeguardingCase.objects.get(message=message)

    def admin_action(self, model, action, pks):
        login_staff(self.client, self.reviewer)
        self.client.post(reverse(f"admin:{model}_changelist"), {"action": action, "_selected_action": pks})

    def test_second_serious_case_keeps_suspension(self):
        first, second = self.serious_report("a"), self.serious_report("b")
        self.assertTrue(second.teacher_suspended)
        self.admin_action("messaging_safeguardingcase", "dismiss", [first.pk])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.SUSPENDED)
        self.admin_action("messaging_safeguardingcase", "dismiss", [second.pk])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.APPROVED)

    def test_manual_suspension_not_lifted_by_closing_a_case(self):
        case = self.serious_report()
        self.admin_action("teachers_teacherprofile", "suspend_teachers", [self.profile.pk])
        self.admin_action("messaging_safeguardingcase", "dismiss", [case.pk])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.SUSPENDED)

    def test_not_upheld_in_change_form_lifts_suspension(self):
        case = self.serious_report()
        login_staff(self.client, self.reviewer)
        self.client.post(reverse("admin:messaging_safeguardingcase_change", args=[case.pk]),
                         {"status": "dismissed", "referred_to": "", "referral_reference": "", "notes": ""})
        case.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual((case.status, case.handled_by), ("dismissed", self.reviewer))
        self.assertEqual(self.profile.status, TeacherProfile.Status.APPROVED)

    def test_long_reason_truncated_not_dropped(self):
        case = self.serious_report()
        self.assertEqual(case.reason, "x" * 255)

    def test_lift_restores_previous_status(self):
        from teachers.services import lift_suspension, suspend

        self.profile.status = TeacherProfile.Status.REJECTED
        self.profile.save()
        suspend(self.profile, "x")
        lift_suspension(self.profile)
        self.assertEqual(self.profile.status, TeacherProfile.Status.REJECTED)

    def test_suspension_ends_all_of_the_teachers_calls(self):
        other = User.objects.create_user("s2", password="pw123456", birth_year=1990)
        Enrollment.objects.create(student=other, course=self.course)
        calls = [self.live_call(), self.live_call(other)]
        self.admin_action("teachers_teacherprofile", "suspend_teachers", [self.profile.pk])
        for call in calls:
            call.refresh_from_db()
            self.assertIsNotNone(call.ended_at)
        rooms = [c.kwargs["json"].get("room") for c in self.livekit_post.call_args_list]
        self.assertEqual(sorted(rooms), sorted(c.room_name for c in calls))

    def test_consent_withdrawal_ends_calls(self):
        call = self.live_call()
        self.client.force_login(self.student)
        self.client.post(reverse("revoke_guardian_consent"))
        call.refresh_from_db()
        self.assertIsNotNone(call.ended_at)

    @override_settings(CALL_HOURS_START=8, CALL_HOURS_END=20)
    def test_cannot_join_after_call_hours_and_token_expires_at_end(self):
        call = self.live_call()
        self.client.force_login(self.student)
        with mock.patch("django.utils.timezone.now", return_value=timezone.make_aware(datetime(2026, 11, 17, 20, 30))):
            self.assertRedirects(self.client.get(reverse("call", args=[call.pk])),
                                 reverse("conversation", args=[call.conversation_id]), fetch_redirect_response=False)
        from .rules import seconds_left_in_call_hours

        self.assertEqual(seconds_left_in_call_hours(timezone.make_aware(datetime(2026, 11, 17, 19, 50))), 600)

    @override_settings(CALL_HOURS_START=8, CALL_HOURS_END=20)
    def test_end_calls_command(self):
        from django.core.management import call_command

        call = self.live_call()
        with mock.patch("django.utils.timezone.now", return_value=timezone.make_aware(datetime(2026, 11, 17, 21, 0))):
            call_command("end_calls", stdout=mock.Mock())
        call.refresh_from_db()
        self.assertIsNotNone(call.ended_at)

    def test_child_can_report_teacher_about_call_they_started(self):
        call = self.live_call()
        notice = Message.objects.create(conversation=call.conversation, sender=self.student, kind="call", call=call)
        self.client.force_login(self.student)
        self.client.post(reverse("report_message", args=[notice.pk]), {"severity": "serious"})
        case = SafeguardingCase.objects.get()
        self.assertEqual(case.reported_user, self.teacher)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, TeacherProfile.Status.SUSPENDED)

    def test_dotdot_paths_refused(self):
        self.client.force_login(self.teacher)
        url = f"/private/consents/{self.teacher.pk}/../../teachers/999/cnic.jpg"
        self.assertEqual(self.client.get(url).status_code, 403)


class ConsentPendingTests(MessagingTestCase):
    def test_pending_consent_blocks_messaging(self):
        self.consent.status = GuardianConsent.Status.PENDING
        self.consent.save()
        self.assertIn("waiting for confirmation", str(block_reason(self.teacher, User.objects.get(pk=self.student.pk))))
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(reverse("start_conversation", args=[self.teacher.pk])), reverse("guardian_consent"))


class ScreeningTests(MessagingTestCase):
    def test_categories_found(self):
        from .screening import screen

        self.assertEqual(screen("mera number ۰۳۰۰-۱۲۳ ۴۵۶۷ hai"), ["contact"])
        self.assertEqual(screen("Kisi ko mat batana, send a pic"), ["photos", "secrecy"])
        self.assertEqual(screen("کل مجھ سے ملو"), ["meeting"])
        self.assertEqual(screen("We went on a picnic. 2 + 3 = 5"), [])
        self.assertEqual(screen("write to me at a.b@example.com"), ["contact"])

    def test_new_message_screened_and_listed_for_review(self):
        conversation, _ = self.open_conversation(self.teacher)
        self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "Send me your photo on whatsapp"})
        self.client.post(reverse("conversation", args=[conversation.pk]), {"text": "Read page 4"})
        flagged = Message.objects.exclude(screening="").get()
        self.assertEqual(flagged.screening, "contact,photos")
        self.assertEqual(conversation.messages.count(), 2)  # never blocked

        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        changelist = reverse("admin:messaging_message_changelist")
        page = self.client.get(changelist, {"screening": "review"}).content.decode()
        self.assertIn("Send me your photo", page)
        self.assertNotIn("Read page 4", page)
        self.client.post(changelist, {"action": "open_case", "_selected_action": [flagged.pk]})
        case = SafeguardingCase.objects.get()
        self.assertEqual((case.reported_user, case.reported_by), (self.teacher, reviewer))
        flagged.refresh_from_db()
        self.assertTrue(flagged.flagged and flagged.screening_reviewed_at)
        self.assertNotIn("Send me your photo", self.client.get(changelist, {"screening": "review"}).content.decode())

    def test_staff_added_term(self):
        from .models import ScreeningTerm
        from .screening import screen

        ScreeningTerm.objects.create(term="  Chocolate  Bar ", category="money")
        self.assertEqual(screen("I will give you a chocolate bar"), ["money"])


@override_settings(MESSAGE_RETENTION_DAYS=730, BACKUP_S3_BUCKET="bucket")
class RetentionTests(MessagingTestCase):
    def setUp(self):
        super().setUp()
        self.conversation, _ = self.open_conversation()
        self.old = timezone.now() - timedelta(days=731)

    def message(self, created_at, **fields):
        message = Message.objects.create(conversation=self.conversation, sender=self.student, **fields)
        Message.objects.filter(pk=message.pk).update(created_at=created_at)
        return message

    def call(self, started_at):
        call = Call.objects.create(conversation=self.conversation, started_by=self.student, kind="audio",
                                   room_name=f"r{started_at:%s}", recording_path=f"call-recordings/x/{started_at:%s}.ogg",
                                   ended_at=started_at)
        Call.objects.filter(pk=call.pk).update(started_at=started_at)
        return call

    def test_old_messages_files_and_recordings_deleted(self):
        from .retention import purge

        old_voice = self.message(self.old, media=SimpleUploadedFile("v.webm", b"voice", "audio/webm"), kind="audio")
        path = old_voice.media.path
        self.message(self.old, text="old")
        recent = self.message(timezone.now(), text="recent")
        old_call, new_call = self.call(self.old), self.call(timezone.now())
        client = mock.Mock()
        self.assertEqual(purge(dry_run=True), (2, 1))
        self.assertEqual(purge(client=client), (2, 1))
        self.assertEqual(list(Message.objects.all()), [recent])
        self.assertEqual(list(Call.objects.all()), [new_call])
        client.delete_object.assert_called_once_with(Bucket="bucket", Key=old_call.recording_path)
        import os

        self.assertFalse(os.path.exists(path))

    def test_reported_conversation_kept(self):
        from .retention import purge

        old = self.message(self.old, text="old")
        SafeguardingCase.objects.create(message=old, reported_by=self.student, reported_user=self.teacher)
        self.call(self.old)
        self.assertEqual(purge(client=mock.Mock()), (0, 0))

    def test_recording_kept_when_bucket_delete_fails(self):
        from .retention import purge

        self.call(self.old)
        client = mock.Mock()
        client.delete_object.side_effect = RuntimeError("down")
        self.assertEqual(purge(client=client), (0, 0))
        self.assertEqual(Call.objects.count(), 1)


@override_settings(**LIVEKIT)
class GuardianPresentTests(MessagingTestCase):
    def setUp(self):
        super().setUp()
        self.consent.guardian_present_on_calls = True
        self.consent.save()
        self.conversation, _ = self.open_conversation()

    def start(self, user, data):
        self.client.force_login(user)
        with mock.patch("messaging.livekit.requests.post") as post:
            post.return_value = mock.Mock(status_code=200, json=lambda: {})
            return self.client.post(reverse("start_call", args=[self.conversation.pk]), data)

    def test_child_must_confirm_guardian_before_starting(self):
        self.start(self.student, {"kind": "audio"})
        self.assertFalse(Call.objects.exists())
        self.start(self.student, {"kind": "audio", "guardian_present": "1"})
        call = Call.objects.get()
        self.assertTrue(call.guardian_required)
        self.assertIsNotNone(call.guardian_confirmed_at)

    def test_child_confirms_before_joining_teacher_call(self):
        self.start(self.teacher, {"kind": "video"})
        call = Call.objects.get()
        self.assertIsNone(call.guardian_confirmed_at)
        self.assertContains(self.client.get(reverse("call", args=[call.pk])), "Greet them")
        self.client.force_login(self.student)
        page = self.client.get(reverse("call", args=[call.pk]))
        self.assertContains(page, "guardian_present")
        self.assertNotIn("token", page.context)
        self.client.post(reverse("call", args=[call.pk]), {"guardian_present": "1"})
        call.refresh_from_db()
        self.assertIsNotNone(call.guardian_confirmed_at)
        self.assertIn("token", self.client.get(reverse("call", args=[call.pk])).context)

    def test_turning_it_off_needs_new_confirmation(self):
        self.client.force_login(self.student)
        self.client.post(reverse("guardian_consent"), {
            "guardian_name": "Amina", "relation": "mother", "guardian_phone": "03001234567", "agree": "on",
        })
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, GuardianConsent.Status.PENDING)
