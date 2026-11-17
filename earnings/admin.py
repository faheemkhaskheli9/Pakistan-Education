from django.contrib import admin, messages

from .models import PayoutRequest, SponsorFund, TeacherEarning
from .services import settle_awaiting_rewards


@admin.register(SponsorFund)
class SponsorFundAdmin(admin.ModelAdmin):
    list_display = ("sponsor_name", "amount_pkr", "balance_pkr", "created_at")
    readonly_fields = ("balance_pkr",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        settled = settle_awaiting_rewards()
        if settled:
            self.message_user(request, f"{settled} waiting teacher reward(s) funded.", messages.SUCCESS)


@admin.register(TeacherEarning)
class TeacherEarningAdmin(admin.ModelAdmin):
    list_display = ("teacher", "source", "amount_pkr", "status", "fund", "created_at")
    list_filter = ("source", "status")


@admin.register(PayoutRequest)
class PayoutRequestAdmin(admin.ModelAdmin):
    list_display = ("teacher", "amount_pkr", "method", "account_number", "status", "created_at")
    list_filter = ("status", "method")
    actions = ["mark_paid", "mark_rejected"]

    @admin.action(description="Mark as paid")
    def mark_paid(self, request, queryset):
        requested = queryset.filter(status=PayoutRequest.Status.REQUESTED)
        held = requested.filter(teacher__teacher_profile__status="suspended")
        if held.exists():
            self.message_user(request, f"{held.count()} payout(s) held: teacher is suspended.", messages.ERROR)
        requested.exclude(pk__in=held).update(status=PayoutRequest.Status.PAID)

    @admin.action(description="Reject")
    def mark_rejected(self, request, queryset):
        queryset.filter(status=PayoutRequest.Status.REQUESTED).update(status=PayoutRequest.Status.REJECTED)
