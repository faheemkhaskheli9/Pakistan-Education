from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from earnings.services import available_balance, reward_completion
from learning import services as learning
from learning.forms import RatingForm
from learning.models import Attempt
from videos.services import playback_options

from .forms import CourseFilterForm, CourseForm, LessonForm, PaymentReferenceForm
from .models import Course, Enrollment, Lesson


def teacher_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_teacher:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def home(request):
    courses = Course.objects.filter(is_published=True).select_related("teacher")[:6]
    return render(request, "courses/home.html", {"courses": courses})


def course_list(request):
    form = CourseFilterForm(request.GET or None)
    courses = Course.objects.filter(is_published=True).select_related("teacher")
    if form.is_valid():
        for field in ("language", "subject", "level"):
            if form.cleaned_data[field]:
                courses = courses.filter(**{field: form.cleaned_data[field]})
    if request.GET.get("free"):
        courses = courses.filter(price_pkr=0)
    return render(request, "courses/course_list.html", {"form": form, "courses": courses})


def course_detail(request, pk):
    course = get_object_or_404(Course, pk=pk)
    is_owner = request.user.is_authenticated and course.teacher_id == request.user.pk
    if not course.is_published and not is_owner:
        raise PermissionDenied
    enrollment = None
    if request.user.is_authenticated:
        enrollment = Enrollment.objects.filter(student=request.user, course=course).first()
    active = enrollment if enrollment and enrollment.is_active else None
    return render(
        request,
        "courses/course_detail.html",
        {
            "course": course,
            "lessons": course.lessons.all(),
            "enrollment": enrollment,
            "is_owner": is_owner,
            "payment_form": PaymentReferenceForm(instance=enrollment) if enrollment else None,
            "rating": learning.rating_summary(course),
            "has_test": learning.course_test_questions(course).exists(),
            "needs_baseline": learning.needs_baseline(active),
            "baseline": learning.course_test(active, Attempt.Kind.BASELINE) if active else None,
            "final": learning.course_test(active, Attempt.Kind.FINAL) if active else None,
            "rating_form": RatingForm(instance=getattr(active, "rating", None))
            if active and active.lesson_progress.exists() else None,
            "gain": learning.learning_gain(course) if is_owner else None,
        },
    )


@require_POST
@login_required
def enroll(request, pk):
    course = get_object_or_404(Course, pk=pk, is_published=True)
    status = Enrollment.Status.ACTIVE if course.is_free else Enrollment.Status.AWAITING_PAYMENT
    Enrollment.objects.get_or_create(student=request.user, course=course, defaults={"status": status})
    return redirect(course)


@require_POST
@login_required
def submit_payment(request, pk):
    enrollment = get_object_or_404(
        Enrollment, course_id=pk, student=request.user, status=Enrollment.Status.AWAITING_PAYMENT
    )
    form = PaymentReferenceForm(request.POST, instance=enrollment)
    if form.is_valid():
        form.save()
        messages.success(request, _("Thank you. Your payment will be confirmed soon."))
    return redirect(enrollment.course)


def lesson_access(request, lesson):
    """Return the student's active enrollment, or None for the course teacher."""
    if not request.user.is_authenticated:
        return None, False
    if lesson.course.teacher_id == request.user.pk:
        return None, True
    profile = getattr(lesson.course.teacher, "teacher_profile", None)
    if profile is not None and profile.status == profile.Status.SUSPENDED:
        return None, False
    enrollment = Enrollment.objects.filter(
        student=request.user, course=lesson.course, status=Enrollment.Status.ACTIVE
    ).first()
    return enrollment, enrollment is not None


@login_required
def lesson_detail(request, pk):
    lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=pk)
    enrollment, allowed = lesson_access(request, lesson)
    if not allowed:
        return redirect(lesson.course)
    if learning.needs_baseline(enrollment):
        return redirect("course_test", lesson.course_id)
    lessons = list(lesson.course.lessons.all())
    index = lessons.index(lesson)
    done = enrollment and enrollment.lesson_progress.filter(lesson=lesson).exists()
    return render(
        request,
        "courses/lesson_detail.html",
        {
            "lesson": lesson,
            "enrollment": enrollment,
            "is_owner": lesson.course.teacher_id == request.user.pk,
            "players": playback_options(lesson),
            "done": done,
            "questions": learning.lesson_questions(lesson),
            "previous": lessons[index - 1] if index > 0 else None,
            "next": lessons[index + 1] if index + 1 < len(lessons) else None,
        },
    )


@require_POST
@login_required
def complete_lesson(request, pk):
    lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=pk)
    enrollment, allowed = lesson_access(request, lesson)
    if not allowed or enrollment is None:
        return redirect(lesson.course)
    if learning.needs_baseline(enrollment):
        return redirect("course_test", lesson.course_id)
    if not learning.lesson_quiz_passed(enrollment, lesson):
        messages.info(request, _("Answer the questions to finish this lesson."))
        return redirect(lesson)
    return finish_lesson(request, enrollment, lesson)


def finish_lesson(request, enrollment, lesson):
    if enrollment.mark_lesson_complete(lesson):
        reward_completion(enrollment)
        messages.success(request, _("Well done! You finished the course."))
        if learning.course_test_questions(lesson.course).exists():
            return redirect("course_test", lesson.course_id)
        return redirect(lesson.course)
    next_lesson = lesson.course.lessons.filter(
        Q(order__gt=lesson.order) | Q(order=lesson.order, pk__gt=lesson.pk)
    ).first()
    return redirect(next_lesson or lesson.course)


@login_required
def dashboard(request):
    if request.user.is_teacher:
        courses = request.user.courses.annotate(
            students=Count("enrollments", distinct=True),
            completions=Count("enrollments", filter=Q(enrollments__completed_at__isnull=False), distinct=True),
        )
        courses = list(courses)
        for course in courses:
            course.gain = learning.learning_gain(course)
            course.rating = learning.rating_summary(course)
        return render(
            request,
            "teach/dashboard.html",
            {
                "courses": courses,
                "balance": available_balance(request.user),
                "profile": getattr(request.user, "teacher_profile", None),
            },
        )
    enrollments = request.user.enrollments.select_related("course")
    return render(request, "courses/student_dashboard.html", {"enrollments": enrollments})


@teacher_required
def course_edit(request, pk=None):
    course = get_object_or_404(Course, pk=pk, teacher=request.user) if pk else Course(teacher=request.user)
    form = CourseForm(request.POST or None, instance=course)
    if request.method == "POST" and form.is_valid():
        course = form.save(commit=False)
        if course.is_published and not request.user.is_verified_teacher:
            # Only verified teachers (CNIC, credentials and intro video checked) can reach children.
            course.is_published = False
            messages.warning(request, _("Saved as draft. You can publish after your teacher profile is verified."))
        elif course.is_published and course.review_status != Course.Review.APPROVED:
            # Our team checks the content before children can see it.
            course.is_published = False
            course.review_status = Course.Review.PENDING
            messages.info(request, _("Sent for review. The course is published when our team approves it."))
        elif course.pk and form.changed_data and set(form.changed_data) != {"is_published"}:
            course.changed_since_review = course.review_status == Course.Review.APPROVED or course.changed_since_review
        course.save()
        return redirect(course)
    return render(request, "teach/course_form.html", {"form": form, "course": course})


@teacher_required
def lesson_edit(request, course_pk=None, pk=None):
    if pk:
        lesson = get_object_or_404(Lesson, pk=pk, course__teacher=request.user)
    else:
        course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
        lesson = Lesson(course=course, order=course.lessons.count() + 1)
    form = LessonForm(request.POST or None, request.FILES or None, instance=lesson)
    if request.method == "POST" and form.is_valid():
        lesson = form.save(commit=False)
        if "video_file" in form.changed_data or (
            lesson.video_file and {"own_content_confirmed", "shows_child", "child_consent_form"} & set(form.changed_data)
        ):
            # A new or changed video must be reviewed again before students see it.
            lesson.video_status = Lesson.VideoStatus.PENDING if lesson.video_file else Lesson.VideoStatus.NONE
            lesson.video_review_note = ""
            lesson.copyright_checked = False
            if lesson.video_file:
                messages.info(request, _("Video sent for review. You will be paid once it is approved."))
        lesson.save()
        if form.changed_data:
            lesson.course.mark_changed()
        return redirect(lesson.course)
    publications = lesson.publications.filter(source_file=lesson.video_file.name) if lesson.pk and lesson.video_file else []
    return render(request, "teach/lesson_form.html", {"form": form, "lesson": lesson, "publications": publications})


@teacher_required
def course_students(request, pk):
    course = get_object_or_404(Course, pk=pk, teacher=request.user)
    enrollments = course.enrollments.select_related("student").order_by("-enrolled_at")
    return render(request, "teach/students.html", {"course": course, "enrollments": enrollments})
