from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from courses.views import teacher_required

from .forms import PayoutRequestForm
from .services import available_balance


@teacher_required
def earnings(request):
    with transaction.atomic():
        # Lock the teacher row so two simultaneous requests cannot overdraw the balance.
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        balance = available_balance(request.user)
        form = PayoutRequestForm(request.POST or None, balance=balance)
        if request.method == "POST" and not request.user.is_verified_teacher:
            messages.error(request, _("Payouts are available after your teacher profile is verified."))
        elif request.method == "POST" and form.is_valid():
            payout = form.save(commit=False)
            payout.teacher = request.user
            payout.save()
            messages.success(request, _("Payout requested."))
            return redirect("earnings")
    return render(
        request,
        "earnings/earnings.html",
        {
            "balance": balance,
            "form": form,
            "earnings": request.user.earnings.select_related("enrollment__course", "lesson__course")[:50],
            "payouts": request.user.payouts.all()[:20],
        },
    )
