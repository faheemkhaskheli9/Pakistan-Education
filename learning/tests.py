import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from accounts.testing import login_staff
from courses.models import Course, Enrollment, Lesson
from earnings.models import SponsorFund, TeacherEarning
from teachers.testing import verify_teacher

from .models import Attempt, Choice, CourseRating, Question
from .services import learning_gain

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


def add_question(course, lesson=None, text="2 + 2 = ?", answers=("3", "4"), correct=1):
    question = Question.objects.create(course=course, lesson=lesson, text=text)
    choices = [Choice.objects.create(question=question, text=a, is_correct=i == correct) for i, a in enumerate(answers)]
    return question, choices


@override_settings(LANGUAGE_CODE="en", QUIZ_PASS_PERCENT=70, COMPLETION_REWARD_PKR=100, MIN_LESSONS_FOR_REWARD=1)
class LearningTestCase(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.teacher = User.objects.create_user("t", password="pw123456", role=User.Role.TEACHER)
        verify_teacher(self.teacher)
        self.student = User.objects.create_user("s", password="pw123456")
        self.course = Course.objects.create(teacher=self.teacher, title="Maths", subject="math", level="primary_lower",
                                            is_published=True, review_status="approved")
        self.lesson = Lesson.objects.create(course=self.course, order=1, title="Adding")
        self.enrollment = Enrollment.objects.create(student=self.student, course=self.course)


class QuizEditorTests(LearningTestCase):
    def post(self, **data):
        self.client.force_login(self.teacher)
        return self.client.post(reverse("lesson_quiz_edit", args=[self.lesson.pk]), data)

    def test_teacher_adds_picture_question(self):
        self.post(text="Which is a cat?", choice_1_text="cat", choice_1_image=SimpleUploadedFile("c.png", PNG, "image/png"),
                  choice_2_text="dog", correct=1,
                  audio=SimpleUploadedFile("q.webm", b"audio", "audio/webm"))
        question = Question.objects.get()
        self.assertEqual((question.lesson, question.course), (self.lesson, self.course))
        self.assertTrue(question.audio)
        self.assertEqual([(c.text, c.is_correct) for c in question.choices.all()], [("cat", True), ("dog", False)])
        self.assertTrue(question.choices.first().image)
        self.course.refresh_from_db()
        self.assertTrue(self.course.changed_since_review)

    def test_invalid_questions_rejected(self):
        self.assertContains(self.post(choice_1_text="a", choice_2_text="b", correct=1), "Write the question")
        self.assertContains(self.post(text="Q", choice_1_text="a", correct=1), "at least two answers")
        self.assertContains(self.post(text="Q", choice_1_text="a", choice_2_text="b", correct=3), "filled answers is correct")
        self.post(text="Q", choice_1_text="a", choice_2_text="b", correct=1,
                  choice_1_image=SimpleUploadedFile("x.exe", b"MZ", "application/octet-stream"))
        self.assertFalse(Question.objects.exists())

    def test_only_own_course(self):
        other = User.objects.create_user("o", password="pw123456", role=User.Role.TEACHER)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("lesson_quiz_edit", args=[self.lesson.pk])).status_code, 404)
        question, _ = add_question(self.course, self.lesson)
        self.client.post(reverse("delete_question", args=[question.pk]))
        self.assertTrue(Question.objects.exists())
        self.client.force_login(self.teacher)
        self.client.post(reverse("delete_question", args=[question.pk]))
        self.assertFalse(Question.objects.exists())


class LessonQuizTests(LearningTestCase):
    def test_must_pass_quiz_to_finish_lesson_and_course(self):
        SponsorFund.objects.create(sponsor_name="NGO", amount_pkr=1000)
        question, (wrong, right) = add_question(self.course, self.lesson)
        self.client.force_login(self.student)
        page = self.client.get(self.lesson.get_absolute_url())
        self.assertContains(page, f'name="q{question.pk}"')
        self.assertNotContains(page, "I finished this lesson")
        self.client.post(reverse("complete_lesson", args=[self.lesson.pk]))
        self.assertFalse(self.enrollment.lesson_progress.exists())
        self.client.post(reverse("submit_lesson_quiz", args=[self.lesson.pk]), {f"q{question.pk}": wrong.pk})
        self.assertFalse(self.enrollment.lesson_progress.exists())
        self.client.post(reverse("submit_lesson_quiz", args=[self.lesson.pk]), {f"q{question.pk}": right.pk})
        self.enrollment.refresh_from_db()
        self.assertIsNotNone(self.enrollment.completed_at)
        self.assertEqual(TeacherEarning.objects.count(), 1)
        self.assertEqual(list(Attempt.objects.values_list("passed", flat=True).order_by("pk")), [False, True])

    def test_choice_from_another_question_does_not_count(self):
        question, _ = add_question(self.course, self.lesson)
        _, (_, other_right) = add_question(self.course, self.lesson, text="other")
        self.client.force_login(self.student)
        self.client.post(reverse("submit_lesson_quiz", args=[self.lesson.pk]), {f"q{question.pk}": other_right.pk})
        self.assertFalse(Attempt.objects.get().passed)

    def test_lesson_without_quiz_unchanged(self):
        self.client.force_login(self.student)
        self.client.post(reverse("complete_lesson", args=[self.lesson.pk]))
        self.assertTrue(self.enrollment.lesson_progress.exists())

    def test_not_enrolled_cannot_submit(self):
        add_question(self.course, self.lesson)
        self.client.force_login(User.objects.create_user("x", password="pw123456"))
        self.client.post(reverse("submit_lesson_quiz", args=[self.lesson.pk]), {})
        self.assertFalse(Attempt.objects.exists())


class CourseTestTests(LearningTestCase):
    def test_baseline_before_lessons_and_final_after(self):
        question, (wrong, right) = add_question(self.course)
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(self.lesson.get_absolute_url()), reverse("course_test", args=[self.course.pk]))
        self.assertContains(self.client.get(self.course.get_absolute_url()), "short test before the first lesson")
        self.client.post(reverse("course_test", args=[self.course.pk]), {f"q{question.pk}": wrong.pk})
        self.assertEqual(Attempt.objects.get(kind="baseline").score, 0)
        self.client.post(reverse("course_test", args=[self.course.pk]), {f"q{question.pk}": right.pk})
        self.assertEqual(Attempt.objects.count(), 1)  # no retake, no final before finishing
        self.assertEqual(self.client.get(self.lesson.get_absolute_url()).status_code, 200)
        response = self.client.post(reverse("complete_lesson", args=[self.lesson.pk]))
        self.assertRedirects(response, reverse("course_test", args=[self.course.pk]), fetch_redirect_response=False)
        self.client.post(reverse("course_test", args=[self.course.pk]), {f"q{question.pk}": right.pk})
        self.client.post(reverse("course_test", args=[self.course.pk]), {f"q{question.pk}": wrong.pk})
        self.assertEqual(Attempt.objects.get(kind="final").score, 1)
        self.assertContains(self.client.get(reverse("course_test", args=[self.course.pk])), "You learned a lot")
        gain = learning_gain(self.course)
        self.assertEqual((gain["measured"], gain["improved"], gain["improved_percent"], gain["average_gain"]), (1, 1, 100, 100))
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("dashboard")), "100% (1)")

    def test_students_already_started_not_sent_back(self):
        self.client.force_login(self.student)
        self.client.post(reverse("complete_lesson", args=[self.lesson.pk]))
        add_question(self.course)  # teacher adds a course test later
        Lesson.objects.create(course=self.course, order=2, title="Two")
        self.assertEqual(self.client.get(self.lesson.get_absolute_url()).status_code, 200)
        self.assertNotContains(self.client.get(reverse("course_test", args=[self.course.pk])), "Before you start")


class RatingTests(LearningTestCase):
    def test_rate_after_a_lesson_comment_private(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(reverse("rate_course", args=[self.course.pk]), {"stars": 5}).status_code, 403)
        self.client.post(reverse("complete_lesson", args=[self.lesson.pk]))
        self.client.post(reverse("rate_course", args=[self.course.pk]), {"stars": 4, "comment": "my phone is 0300"})
        self.client.post(reverse("rate_course", args=[self.course.pk]), {"stars": 2})
        rating = CourseRating.objects.get()
        self.assertEqual(rating.stars, 2)
        self.client.logout()
        page = self.client.get(self.course.get_absolute_url())
        self.assertContains(page, "2.0 ★ (1)")
        self.assertNotContains(page, "0300")

    @override_settings(RATING_REREVIEW_BELOW=3.0, RATING_REREVIEW_MIN_COUNT=3)
    def test_low_rated_teacher_listed_for_rereview(self):
        for i in range(3):
            student = User.objects.create_user(f"k{i}", password="pw123456")
            CourseRating.objects.create(enrollment=Enrollment.objects.create(student=student, course=self.course), stars=2)
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        page = self.client.get(reverse("admin:teachers_teacherprofile_changelist") + "?rereview=yes")
        self.assertContains(page, "2.0 ★ (3)")


class CourseReviewTests(LearningTestCase):
    def test_publishing_needs_review_then_admin_approves(self):
        self.client.force_login(self.teacher)
        data = {"title": "New", "language": "ur", "subject": "math", "level": "primary_lower", "price_pkr": 0, "is_published": "on"}
        self.client.post(reverse("course_create"), data)
        course = Course.objects.get(title="New")
        self.assertEqual((course.is_published, course.review_status), (False, "pending"))
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        self.client.post(reverse("admin:courses_course_changelist"), {"action": "approve_course", "_selected_action": [course.pk]})
        course.refresh_from_db()
        self.assertEqual((course.is_published, course.review_status, course.reviewed_by), (True, "approved", reviewer))
        # Later lesson edits are flagged for a spot check, but stay visible.
        self.client.force_login(self.teacher)
        self.client.post(reverse("lesson_create", args=[course.pk]), {"order": 1, "title": "L1", "body": "text"})
        course.refresh_from_db()
        self.assertTrue(course.changed_since_review and course.is_published)
        # Unpublish and publish again: no new review needed.
        self.client.post(reverse("course_edit", args=[course.pk]), {**data, "is_published": ""})
        self.client.post(reverse("course_edit", args=[course.pk]), data)
        course.refresh_from_db()
        self.assertTrue(course.is_published)

    def test_unverified_teachers_course_not_approved(self):
        course = Course.objects.create(teacher=User.objects.create_user("u", password="pw123456", role="teacher"),
                                       title="U", subject="math", level="middle", review_status="pending")
        reviewer = User.objects.create_user("r", password="pw123456", is_staff=True, is_superuser=True)
        login_staff(self.client, reviewer)
        self.client.post(reverse("admin:courses_course_changelist"), {"action": "approve_course", "_selected_action": [course.pk]})
        course.refresh_from_db()
        self.assertFalse(course.is_published)

    def test_teacher_pages_render(self):
        add_question(self.course, self.lesson)
        add_question(self.course)
        self.client.force_login(self.teacher)
        for url in (self.course.get_absolute_url(), self.lesson.get_absolute_url(), reverse("dashboard"),
                    reverse("lesson_quiz_edit", args=[self.lesson.pk]), reverse("course_test_edit", args=[self.course.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)

