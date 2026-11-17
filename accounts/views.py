from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import totp
from .forms import GuardianConsentForm, SignupForm, TwoFactorForm
from .middleware import SESSION_KEY
from .models import GuardianConsent, StaffTwoFactor

MAX_CODE_ATTEMPTS = 5


def signup(request):
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("dashboard")
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def guardian_consent(request):
    if not request.user.is_student:
        raise PermissionDenied
    consent = GuardianConsent.objects.filter(student=request.user).first()
    form = GuardianConsentForm(request.POST or None, instance=consent)
    if request.method == "POST" and form.is_valid():
        consent = form.save(commit=False)
        consent.student = request.user
        consent.given_at, consent.revoked_at = timezone.now(), None
        consent.save()
        messages.success(request, _("Thank you. Guardian consent saved."))
        return redirect("guardian_consent")
    return render(request, "accounts/guardian_consent.html", {"form": form, "consent": consent})


@require_POST
@login_required
def revoke_guardian_consent(request):
    GuardianConsent.objects.filter(student=request.user, revoked_at__isnull=True).update(revoked_at=timezone.now())
    messages.success(request, _("Consent withdrawn. Teachers can no longer message or call this child."))
    return redirect("guardian_consent")


@login_required
def two_factor(request):
    """Set up (first time) or enter the authenticator code. Required for every staff login."""
    if not request.user.is_staff:
        raise PermissionDenied
    device, _created = StaffTwoFactor.objects.get_or_create(user=request.user, defaults={"secret": totp.new_secret()})
    next_url = request.POST.get("next") or request.GET.get("next") or "/admin/"
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = "/admin/"
    form = TwoFactorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        step = totp.matching_step(device.secret, form.cleaned_data["code"], device.last_step)
        if step is not None:
            device.last_step = step
            device.confirmed_at = device.confirmed_at or timezone.now()
            device.save(update_fields=["last_step", "confirmed_at"])
            request.session[SESSION_KEY] = True
            request.session.pop("staff_2fa_failures", None)
            return redirect(next_url)
        failures = request.session.get("staff_2fa_failures", 0) + 1
        request.session["staff_2fa_failures"] = failures
        if failures >= MAX_CODE_ATTEMPTS:
            logout(request)
            messages.error(request, _("Too many wrong codes. Log in again."))
            return redirect("login")
        form.add_error("code", _("Wrong or expired code."))
    setup = device.confirmed_at is None
    return render(request, "accounts/two_factor.html", {
        "form": form, "setup": setup, "next": next_url,
        "secret": device.secret if setup else "",
        "uri": totp.provisioning_uri(device.secret, request.user.username, settings.TWO_FACTOR_ISSUER) if setup else "",
    })
