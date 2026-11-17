from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from courses.models import Course, Enrollment, Lesson
from courses.views import finish_lesson, lesson_access, teacher_required

from . import services
from .forms import QuestionForm, RatingForm
from .models import Attempt, Question


# --- Teachers: write quizzes and the course test ---

@teacher_required
def edit_questions(request, course_pk=None, lesson_pk=None):
    """A lesson's quiz (lesson_pk) or the course test taken before and after the course (course_pk)."""
    if lesson_pk:
        lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=lesson_pk, course__teacher=request.user)
        course = lesson.course
    else:
        lesson, course = None, get_object_or_404(Course, pk=course_pk, teacher=request.user)
    questions = Question.objects.filter(course=course, lesson=lesson).prefetch_related("choices")
    form = QuestionForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        form.save_with_choices(course, lesson)
        course.mark_changed()
        messages.success(request, _("Question added."))
        return redirect(request.path)
    return render(request, "learning/edit_questions.html", {
        "course": course, "lesson": lesson, "questions": questions, "form": form,
    })


@require_POST
@teacher_required
def delete_question(request, pk):
    question = get_object_or_404(Question.objects.select_related("course"), pk=pk, course__teacher=request.user)
    question.delete()
    question.course.mark_changed()
    if question.lesson_id:
        return redirect("lesson_quiz_edit", question.lesson_id)
    return redirect("course_test_edit", question.course_id)


# --- Students ---

@require_POST
@login_required
def submit_lesson_quiz(request, pk):
    lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=pk)
    enrollment, allowed = lesson_access(request, lesson)
    if not allowed or enrollment is None:
        return redirect(lesson.course)
    if services.needs_baseline(enrollment):
        return redirect("course_test", lesson.course_id)
    attempt = services.record(enrollment, Attempt.Kind.LESSON, list(services.lesson_questions(lesson)), request.POST, lesson=lesson)
    if not attempt.passed:
        messages.warning(request, _("You got %(score)s of %(total)s right. Watch the lesson again and try once more.")
                         % {"score": attempt.score, "total": attempt.total})
        return redirect(lesson)
    messages.success(request, _("Well done! %(score)s of %(total)s right.") % {"score": attempt.score, "total": attempt.total})
    return finish_lesson(request, enrollment, lesson)


@login_required
def course_test(request, pk):
    """The same test before the first lesson (baseline) and after the last one (final), once each."""
    course = get_object_or_404(Course, pk=pk)
    enrollment = Enrollment.objects.filter(student=request.user, course=course, status=Enrollment.Status.ACTIVE).first()
    if enrollment is None:
        return redirect(course)
    questions = list(services.course_test_questions(course))
    baseline = services.course_test(enrollment, Attempt.Kind.BASELINE)
    final = services.course_test(enrollment, Attempt.Kind.FINAL)
    if not questions:
        return redirect(course)
    if baseline is None and not enrollment.lesson_progress.exists():
        kind = Attempt.Kind.BASELINE
    elif enrollment.completed_at and final is None:
        kind = Attempt.Kind.FINAL
    else:
        kind = None  # nothing to take now: show results
    if request.method == "POST" and kind:
        try:
            with transaction.atomic():
                services.record(enrollment, kind, questions, request.POST)
        except IntegrityError:
            pass  # sent twice: the first answers count
        if kind == Attempt.Kind.BASELINE:
            messages.success(request, _("Thank you. Now start the first lesson."))
            first = course.lessons.first()
            return redirect(first or course)
        return redirect("course_test", course.pk)
    return render(request, "learning/course_test.html", {
        "course": course, "questions": questions if kind else [], "kind": kind, "baseline": baseline, "final": final,
    })


@require_POST
@login_required
def rate_course(request, pk):
    enrollment = get_object_or_404(Enrollment, course_id=pk, student=request.user, status=Enrollment.Status.ACTIVE)
    if not enrollment.lesson_progress.exists():
        raise PermissionDenied  # rate after finishing at least one lesson
    form = RatingForm(request.POST, instance=getattr(enrollment, "rating", None))
    if form.is_valid():
        rating = form.save(commit=False)
        rating.enrollment = enrollment
        rating.save()
        messages.success(request, _("Thank you for your rating."))
    return redirect(enrollment.course)
