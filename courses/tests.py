import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from earnings.models import PayoutRequest, SponsorFund, TeacherEarning
from teachers.testing import verify_teacher
from earnings.services import approve_video_lesson, available_balance, record_sale, settle_awaiting_rewards

from .models import Course, Enrollment, Lesson, youtube_id


@override_settings(COMPLETION_REWARD_PKR=100, MIN_LESSONS_FOR_REWARD=2, MIN_PAYOUT_PKR=100, LANGUAGE_CODE="en")
class PlatformTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER)
        self.student = User.objects.create_user("s", password="pw123456")
        self.course = Course.objects.create(
            teacher=self.teacher, title="Math", subject="math", level="primary_lower", language="sd", is_published=True
        )
        self.l1 = Lesson.objects.create(course=self.course, order=1, title="One")
        self.l2 = Lesson.objects.create(course=self.course, order=2, title="Two")

    def finish_course(self):
        self.client.login(username="s", password="pw123456")
        self.client.post(reverse("enroll", args=[self.course.pk]))
        self.client.post(reverse("complete_lesson", args=[self.l1.pk]))
        self.client.post(reverse("complete_lesson", args=[self.l2.pk]))
        return Enrollment.objects.get(student=self.student, course=self.course)

    def test_course_list_filters_by_language(self):
        Course.objects.create(teacher=self.teacher, title="Hisaab", subject="math", level="middle", language="ps", is_published=True)
        response = self.client.get(reverse("course_list"), {"language": "sd"})
        self.assertContains(response, "Math")
        self.assertNotContains(response, "Hisaab")

    def test_lesson_requires_enrollment(self):
        self.client.login(username="s", password="pw123456")
        response = self.client.get(reverse("lesson_detail", args=[self.l1.pk]))
        self.assertRedirects(response, self.course.get_absolute_url())

    def test_completion_pays_teacher_from_sponsor_fund(self):
        fund = SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        enrollment = self.finish_course()
        self.assertIsNotNone(enrollment.completed_at)
        earning = TeacherEarning.objects.get(enrollment=enrollment)
        self.assertEqual(earning.status, TeacherEarning.Status.AVAILABLE)
        fund.refresh_from_db()
        self.assertEqual(fund.balance_pkr, 900)
        self.assertEqual(available_balance(self.teacher), 100)

    def test_completion_waits_for_funds_then_settles(self):
        enrollment = self.finish_course()
        earning = TeacherEarning.objects.get(enrollment=enrollment)
        self.assertEqual(earning.status, TeacherEarning.Status.AWAITING_FUNDS)
        self.assertEqual(available_balance(self.teacher), 0)
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=500)
        self.assertEqual(settle_awaiting_rewards(), 1)
        self.assertEqual(available_balance(self.teacher), 100)

    @override_settings(MIN_LESSONS_FOR_REWARD=3)
    def test_no_reward_for_short_course(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        self.finish_course()
        self.assertFalse(TeacherEarning.objects.exists())

    def test_reward_paid_once(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        self.finish_course()
        self.client.post(reverse("complete_lesson", args=[self.l2.pk]))
        self.assertEqual(TeacherEarning.objects.count(), 1)

    def test_paid_course_needs_payment_confirmation(self):
        self.course.price_pkr = 300
        self.course.save()
        self.client.login(username="s", password="pw123456")
        self.client.post(reverse("enroll", args=[self.course.pk]))
        enrollment = Enrollment.objects.get(student=self.student)
        self.assertEqual(enrollment.status, Enrollment.Status.AWAITING_PAYMENT)
        self.assertRedirects(self.client.get(reverse("lesson_detail", args=[self.l1.pk])), self.course.get_absolute_url())
        enrollment.status = Enrollment.Status.ACTIVE
        enrollment.save()
        self.assertEqual(record_sale(enrollment).amount_pkr, 240)

    def test_payout_cannot_exceed_balance(self):
        verify_teacher(self.teacher)
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        self.finish_course()
        self.client.login(username="t", password="pw123456")
        data = {"amount_pkr": 500, "method": "jazzcash", "account_number": "03001234567"}
        self.client.post(reverse("earnings"), data)
        self.assertFalse(PayoutRequest.objects.exists())
        data["amount_pkr"] = 100
        self.client.post(reverse("earnings"), data)
        self.assertEqual(PayoutRequest.objects.count(), 1)
        self.assertEqual(available_balance(self.teacher), 0)

    def test_unverified_teacher_cannot_publish_or_withdraw(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        self.finish_course()
        self.client.force_login(self.teacher)
        self.client.post(reverse("course_create"), {"title": "New", "language": "ur", "subject": "math",
                                                   "level": "primary_lower", "price_pkr": 0, "is_published": "on"})
        self.assertFalse(Course.objects.get(title="New").is_published)
        self.client.post(reverse("earnings"), {"amount_pkr": 100, "method": "jazzcash", "account_number": "03001234567"})
        self.assertFalse(PayoutRequest.objects.exists())

    def test_only_teachers_create_courses(self):
        self.client.login(username="s", password="pw123456")
        self.assertEqual(self.client.get(reverse("course_create")).status_code, 403)

    def test_teacher_cannot_edit_others_course(self):
        other = User.objects.create_user("o", password="pw123456", role=User.Role.TEACHER)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("course_edit", args=[self.course.pk])).status_code, 404)

    def test_signup_as_teacher(self):
        self.client.post(
            reverse("signup"),
            {"username": "new", "first_name": "N", "role": "teacher", "preferred_language": "ur",
             "password1": "pw123456x", "password2": "pw123456x", "accept_terms": "on"},
        )
        self.assertTrue(User.objects.get(username="new").is_teacher)

    def test_pages_render(self):
        for url in (reverse("home"), reverse("course_list"), self.course.get_absolute_url(), reverse("service_worker")):
            self.assertEqual(self.client.get(url).status_code, 200)


@override_settings(VIDEO_LESSON_REWARD_PKR=300, LANGUAGE_CODE="en")
class VideoLessonTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        override = override_settings(MEDIA_ROOT=self.media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER)
        self.student = User.objects.create_user("s", password="pw123456")
        self.course = Course.objects.create(
            teacher=self.teacher, title="Science", subject="science", level="middle", is_published=True
        )
        Enrollment.objects.create(student=self.student, course=self.course)

    def upload(self, name="lecture.webm", lesson=None):
        self.client.force_login(self.teacher)
        url = reverse("lesson_edit", args=[lesson.pk]) if lesson else reverse("lesson_create", args=[self.course.pk])
        video = SimpleUploadedFile(name, b"\x1a\x45\xdf\xa3 fake video", content_type="video/webm")
        return self.client.post(url, {"order": 1, "title": "Plants", "video_file": video, "own_content_confirmed": "on"})

    def test_youtube_links(self):
        for url in (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com/watch?feature=share&v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=10",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://m.youtube.com/embed/dQw4w9WgXcQ",
        ):
            self.assertEqual(youtube_id(url), "dQw4w9WgXcQ", url)
        self.assertIsNone(youtube_id("https://example.com/video.mp4"))

    def test_youtube_embedded_for_student(self):
        lesson = Lesson.objects.create(course=self.course, title="L", video_url="https://youtu.be/dQw4w9WgXcQ")
        self.client.force_login(self.student)
        self.assertContains(self.client.get(lesson.get_absolute_url()), "youtube-nocookie.com/embed/dQw4w9WgXcQ")

    def test_invalid_youtube_link_rejected(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("lesson_create", args=[self.course.pk]),
                         {"order": 1, "title": "L", "video_url": "https://youtube.com/watch?x=1"})
        self.assertFalse(Lesson.objects.exists())

    def test_uploaded_video_hidden_until_approved_then_paid(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        self.upload()
        lesson = Lesson.objects.get()
        self.assertEqual(lesson.video_status, Lesson.VideoStatus.PENDING)
        self.assertFalse(TeacherEarning.objects.exists())

        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(lesson.get_absolute_url()), "<video")

        earning = approve_video_lesson(lesson)
        self.assertEqual((earning.amount_pkr, earning.status), (300, TeacherEarning.Status.AVAILABLE))
        self.assertEqual(available_balance(self.teacher), 300)
        self.assertContains(self.client.get(lesson.get_absolute_url()), "<video")

    def test_replaced_video_reviewed_again_but_paid_once(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        self.upload()
        lesson = Lesson.objects.get()
        approve_video_lesson(lesson)
        self.upload(lesson=lesson)
        lesson.refresh_from_db()
        self.assertEqual(lesson.video_status, Lesson.VideoStatus.PENDING)
        approve_video_lesson(lesson)
        self.assertEqual(TeacherEarning.objects.count(), 1)

    def test_video_waits_for_funds(self):
        self.upload()
        earning = approve_video_lesson(Lesson.objects.get())
        self.assertEqual(earning.status, TeacherEarning.Status.AWAITING_FUNDS)
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=500)
        settle_awaiting_rewards()
        self.assertEqual(available_balance(self.teacher), 300)

    def test_non_video_file_rejected(self):
        self.upload(name="virus.exe")
        self.assertFalse(Lesson.objects.exists())

    def test_video_needs_own_content_confirmation_and_child_consent(self):
        self.client.force_login(self.teacher)
        url = reverse("lesson_create", args=[self.course.pk])
        video = lambda: SimpleUploadedFile("v.webm", b"\x1a\x45\xdf\xa3 v", content_type="video/webm")
        self.client.post(url, {"order": 1, "title": "A", "video_file": video()})
        self.assertFalse(Lesson.objects.exists())
        self.client.post(url, {"order": 1, "title": "A", "video_file": video(), "own_content_confirmed": "on", "shows_child": "on"})
        self.assertFalse(Lesson.objects.exists())
        with tempfile.TemporaryDirectory() as private, override_settings(PRIVATE_MEDIA_ROOT=private):
            self.client.post(url, {"order": 1, "title": "A", "video_file": video(), "own_content_confirmed": "on",
                                   "shows_child": "on", "child_consent_form": SimpleUploadedFile("c.png", b"\x89PNG", "image/png")})
            lesson = Lesson.objects.get()
            consent_url = lesson.child_consent_form.url
            self.assertTrue(consent_url.startswith(f"/private/consents/{self.teacher.pk}/"))
            self.assertEqual(self.client.get(consent_url).status_code, 200)
            self.client.force_login(self.student)
            self.assertEqual(self.client.get(consent_url).status_code, 403)

    def test_reviewer_approval_checks_copyright_and_teacher(self):
        from accounts.testing import login_staff
        from teachers.testing import verify_teacher
        from videos.services import approve_and_publish

        self.upload()
        lesson = Lesson.objects.get()
        with self.assertRaises(ValueError):
            approve_and_publish(lesson)  # teacher not verified, copyright not checked
        verify_teacher(self.teacher)
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        lesson.shows_child = True
        lesson.save()
        changelist = reverse("admin:courses_lesson_changelist")
        self.client.post(changelist, {"action": "approve_video", "_selected_action": [lesson.pk]})
        lesson.refresh_from_db()
        self.assertEqual(lesson.video_status, Lesson.VideoStatus.PENDING)  # no child consent form
        lesson.shows_child = False
        lesson.save()
        self.client.post(changelist, {"action": "approve_video", "_selected_action": [lesson.pk]})
        lesson.refresh_from_db()
        self.assertEqual(lesson.video_status, Lesson.VideoStatus.APPROVED)
        self.assertTrue(lesson.copyright_checked)

    def test_changing_consent_details_needs_new_review(self):
        from teachers.testing import verify_teacher

        verify_teacher(self.teacher)
        self.upload()
        lesson = Lesson.objects.get()
        lesson.copyright_checked = True
        lesson.save()
        approve_video_lesson(lesson)
        with tempfile.TemporaryDirectory() as private, override_settings(PRIVATE_MEDIA_ROOT=private):
            self.client.post(reverse("lesson_edit", args=[lesson.pk]),
                             {"order": 1, "title": "Plants", "own_content_confirmed": "on", "shows_child": "on",
                              "child_consent_form": SimpleUploadedFile("c.png", b"\x89PNG", "image/png")})
        lesson.refresh_from_db()
        self.assertEqual(lesson.video_status, Lesson.VideoStatus.PENDING)
        self.assertFalse(lesson.copyright_checked)
