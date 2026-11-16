from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class SponsorFund(models.Model):
    """Money given by donors, NGOs, CSR programs or government to pay teachers."""

    sponsor_name = models.CharField(max_length=200)
    sponsor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="funds"
    )
    amount_pkr = models.PositiveIntegerField()
    balance_pkr = models.PositiveIntegerField(editable=False)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs):
        if self._state.adding and self.balance_pkr is None:
            self.balance_pkr = self.amount_pkr
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.sponsor_name}: {self.balance_pkr}/{self.amount_pkr} PKR"


class TeacherEarning(models.Model):
    class Source(models.TextChoices):
        COMPLETION_REWARD = "completion", _("Student completed course")
        COURSE_SALE = "sale", _("Course sale")
        VIDEO_LESSON = "video", _("Approved video lesson")

    class Status(models.TextChoices):
        AVAILABLE = "available", _("Available")
        AWAITING_FUNDS = "awaiting_funds", _("Awaiting sponsor funds")

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="earnings")
    enrollment = models.ForeignKey(
        "courses.Enrollment", on_delete=models.PROTECT, null=True, blank=True, related_name="earnings"
    )
    lesson = models.ForeignKey(
        "courses.Lesson", on_delete=models.SET_NULL, null=True, blank=True, related_name="earnings"
    )
    fund = models.ForeignKey(SponsorFund, on_delete=models.PROTECT, null=True, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices)
    status = models.CharField(max_length=20, choices=Status.choices)
    amount_pkr = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "source"], name="one_earning_per_enrollment_source"),
            models.UniqueConstraint(fields=["lesson", "source"], name="one_earning_per_lesson_source"),
        ]

    @property
    def course(self):
        if self.enrollment_id:
            return self.enrollment.course
        return self.lesson.course if self.lesson_id else None


class PayoutRequest(models.Model):
    class Method(models.TextChoices):
        JAZZCASH = "jazzcash", "JazzCash"
        EASYPAISA = "easypaisa", "Easypaisa"
        BANK = "bank", _("Bank account")

    class Status(models.TextChoices):
        REQUESTED = "requested", _("Requested")
        PAID = "paid", _("Paid")
        REJECTED = "rejected", _("Rejected")

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payouts")
    amount_pkr = models.PositiveIntegerField(_("amount (PKR)"))
    method = models.CharField(_("method"), max_length=10, choices=Method.choices)
    account_number = models.CharField(_("account / mobile number"), max_length=34)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
