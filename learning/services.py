from django.conf import settings
from django.db.models import Avg, Count

from .models import Attempt, CourseRating, Question


def lesson_questions(lesson):
    return Question.objects.filter(lesson=lesson).prefetch_related("choices")


def course_test_questions(course):
    return Question.objects.filter(course=course, lesson__isnull=True).prefetch_related("choices")


def grade(questions, data):
    """Score submitted answers (field name q<question id> = choice id). Unanswered questions count as wrong."""
    score, answers = 0, {}
    for question in questions:
        chosen = str(data.get(f"q{question.pk}", ""))
        answers[str(question.pk)] = chosen
        if any(str(c.pk) == chosen and c.is_correct for c in question.choices.all()):
            score += 1
    return score, len(questions), answers


def passes(score, total):
    return total == 0 or score * 100 >= settings.QUIZ_PASS_PERCENT * total


def record(enrollment, kind, questions, data, lesson=None):
    score, total, answers = grade(questions, data)
    return Attempt.objects.create(
        enrollment=enrollment, kind=kind, lesson=lesson, score=score, total=total,
        passed=passes(score, total), answers=answers,
    )


def lesson_quiz_passed(enrollment, lesson):
    if not lesson.questions.exists():
        return True
    return enrollment.attempts.filter(kind=Attempt.Kind.LESSON, lesson=lesson, passed=True).exists()


def course_test(enrollment, kind):
    return enrollment.attempts.filter(kind=kind).first()


def needs_baseline(enrollment):
    """The course has a test and this student has not taken it yet, nor started the lessons
    (students who joined before the test was added are not sent back to it)."""
    return (
        enrollment is not None
        and Question.objects.filter(course=enrollment.course, lesson__isnull=True).exists()
        and not enrollment.attempts.filter(kind=Attempt.Kind.BASELINE).exists()
        and not enrollment.lesson_progress.exists()
    )


def learning_gain(course):
    """Students with both tests: how many, and how many scored higher after the course."""
    pairs = {}
    for attempt in Attempt.objects.filter(enrollment__course=course, kind__in=[Attempt.Kind.BASELINE, Attempt.Kind.FINAL]):
        pairs.setdefault(attempt.enrollment_id, {})[attempt.kind] = attempt.percent
    both = [p for p in pairs.values() if len(p) == 2]
    improved = sum(1 for p in both if p[Attempt.Kind.FINAL] > p[Attempt.Kind.BASELINE])
    return {
        "measured": len(both),
        "improved": improved,
        "improved_percent": round(improved * 100 / len(both)) if both else None,
        "average_gain": round(sum(p["final"] - p["baseline"] for p in both) / len(both)) if both else None,
    }


def rating_summary(course):
    return CourseRating.objects.filter(enrollment__course=course).aggregate(average=Avg("stars"), count=Count("id"))
