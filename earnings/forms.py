from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from .models import PayoutRequest


class PayoutRequestForm(forms.ModelForm):
    class Meta:
        model = PayoutRequest
        fields = ("amount_pkr", "method", "account_number")

    def __init__(self, *args, balance=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.balance = balance

    def clean_amount_pkr(self):
        amount = self.cleaned_data["amount_pkr"]
        if amount < settings.MIN_PAYOUT_PKR:
            raise forms.ValidationError(_("Minimum payout is %(min)s PKR.") % {"min": settings.MIN_PAYOUT_PKR})
        if amount > self.balance:
            raise forms.ValidationError(_("Amount is more than your available balance."))
        return amount
