from django.conf import settings
from django.db import transaction
from django.db.models import Sum

from .models import PayoutRequest, SponsorFund, TeacherEarning


def _take_from_funds(amount):
    """Deduct amount from the oldest fund that can cover it. Returns the fund or None."""
    fund = (
        SponsorFund.objects.select_for_update()
        .filter(balance_pkr__gte=amount)
        .order_by("created_at")
        .first()
    )
    if fund:
        fund.balance_pkr -= amount
        fund.save(update_fields=["balance_pkr"])
    return fund


@transaction.atomic
def reward_completion(enrollment):
    """Pay the teacher a sponsor-funded reward when a student completes a free course."""
    course = enrollment.course
    if (
        not course.is_free
        or enrollment.student_id == course.teacher_id
        or course.lessons.count() < settings.MIN_LESSONS_FOR_REWARD
        or TeacherEarning.objects.filter(enrollment=enrollment, source=TeacherEarning.Source.COMPLETION_REWARD).exists()
    ):
        return None
    amount = settings.COMPLETION_REWARD_PKR
    fund = _take_from_funds(amount)
    return TeacherEarning.objects.create(
        teacher=course.teacher,
        enrollment=enrollment,
        fund=fund,
        source=TeacherEarning.Source.COMPLETION_REWARD,
        status=TeacherEarning.Status.AVAILABLE if fund else TeacherEarning.Status.AWAITING_FUNDS,
        amount_pkr=amount,
    )


@transaction.atomic
def approve_video_lesson(lesson):
    """Approve a teacher's recorded video and pay the video fee from sponsor funds (once per lesson)."""
    lesson.video_status = lesson.VideoStatus.APPROVED
    lesson.video_review_note = ""
    lesson.save(update_fields=["video_status", "video_review_note"])
    if TeacherEarning.objects.filter(lesson=lesson, source=TeacherEarning.Source.VIDEO_LESSON).exists():
        return None
    amount = settings.VIDEO_LESSON_REWARD_PKR
    fund = _take_from_funds(amount)
    return TeacherEarning.objects.create(
        teacher=lesson.course.teacher,
        lesson=lesson,
        fund=fund,
        source=TeacherEarning.Source.VIDEO_LESSON,
        status=TeacherEarning.Status.AVAILABLE if fund else TeacherEarning.Status.AWAITING_FUNDS,
        amount_pkr=amount,
    )


@transaction.atomic
def settle_awaiting_rewards():
    """Fund rewards that were earned while sponsor funds were empty (oldest first)."""
    settled = 0
    pending = TeacherEarning.objects.select_for_update().filter(
        status=TeacherEarning.Status.AWAITING_FUNDS
    ).order_by("created_at")
    for earning in pending:
        fund = _take_from_funds(earning.amount_pkr)
        if not fund:
            break
        earning.fund = fund
        earning.status = TeacherEarning.Status.AVAILABLE
        earning.save(update_fields=["fund", "status"])
        settled += 1
    return settled


@transaction.atomic
def record_sale(enrollment):
    """Credit the teacher's share of a confirmed paid enrollment."""
    course = enrollment.course
    if course.is_free:
        return None
    earning, _ = TeacherEarning.objects.get_or_create(
        enrollment=enrollment,
        source=TeacherEarning.Source.COURSE_SALE,
        defaults={
            "teacher": course.teacher,
            "status": TeacherEarning.Status.AVAILABLE,
            "amount_pkr": int(course.price_pkr * settings.TEACHER_SALE_SHARE),
        },
    )
    return earning


def available_balance(teacher):
    earned = (
        TeacherEarning.objects.filter(teacher=teacher, status=TeacherEarning.Status.AVAILABLE)
        .aggregate(total=Sum("amount_pkr"))["total"]
        or 0
    )
    withdrawn = (
        PayoutRequest.objects.filter(teacher=teacher)
        .exclude(status=PayoutRequest.Status.REJECTED)
        .aggregate(total=Sum("amount_pkr"))["total"]
        or 0
    )
    return earned - withdrawn
