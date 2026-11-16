from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from earnings.models import PayoutRequest, SponsorFund, TeacherEarning
from earnings.services import available_balance, record_sale, settle_awaiting_rewards

from .models import Course, Enrollment, Lesson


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
             "password1": "pw123456x", "password2": "pw123456x"},
        )
        self.assertTrue(User.objects.get(username="new").is_teacher)

    def test_pages_render(self):
        for url in (reverse("home"), reverse("course_list"), self.course.get_absolute_url(), reverse("service_worker")):
            self.assertEqual(self.client.get(url).status_code, 200)
