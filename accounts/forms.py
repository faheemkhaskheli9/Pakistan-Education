import re

from django import forms
from django.db.models import Q
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import GuardianConsent, User, normalize_phone


class SignupForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=[(User.Role.STUDENT, User.Role.STUDENT.label), (User.Role.TEACHER, User.Role.TEACHER.label)]
    )
    accept_terms = forms.BooleanField(label=_("I accept the terms of service and privacy policy"))

    class Meta:
        model = User
        fields = ("username", "first_name", "role", "birth_year", "phone", "district", "preferred_language")

    def clean_birth_year(self):
        year = self.cleaned_data.get("birth_year")
        if year is not None and not (1900 <= year <= timezone.localdate().year):
            raise forms.ValidationError(_("Enter a valid year."))
        return year

    def clean_phone(self):
        return normalize_phone(self.cleaned_data.get("phone"))

    def save(self, commit=True):
        user = super().save(commit=False)
        user.accepted_terms_at = timezone.now()
        if commit:
            user.save()
        return user


class GuardianConsentForm(forms.ModelForm):
    agree = forms.BooleanField(
        label=_("I am the parent or guardian of this child. I allow them to message and call verified teachers. "
                "I understand that all messages and calls are recorded and checked by the safety team.")
    )

    class Meta:
        model = GuardianConsent
        fields = ("guardian_name", "relation", "guardian_phone", "female_teachers_only", "guardian_present_on_calls")
        widgets = {"guardian_phone": forms.TextInput(attrs={"inputmode": "tel", "placeholder": "03XX-XXXXXXX"})}

    def clean_guardian_phone(self):
        phone = normalize_phone(self.cleaned_data["guardian_phone"])
        if not re.fullmatch(r"03\d{9}", phone):
            raise forms.ValidationError(_("Enter a mobile number like 03001234567."))
        # A teacher's or staff member's number can never be a child's guardian number.
        others = User.objects.filter(Q(role=User.Role.TEACHER) | Q(is_staff=True)).exclude(phone="").values_list("phone", flat=True)
        if phone in {normalize_phone(p) for p in others}:
            raise forms.ValidationError(_("This number cannot be used. Enter the number of the child's parent or guardian."))
        return phone


class PhoneCodeForm(forms.Form):
    code = forms.CharField(
        label=_("Code sent to the guardian's phone"), max_length=8,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code"}),
    )


class TwoFactorForm(forms.Form):
    code = forms.CharField(
        label=_("6-digit code from your authenticator app"), max_length=8,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "autofocus": True}),
    )
