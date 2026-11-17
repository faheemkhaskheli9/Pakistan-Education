from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import sms, totp
from .forms import GuardianConsentForm, PhoneCodeForm, SignupForm, TwoFactorForm
from .middleware import SESSION_KEY
from .models import GuardianConsent, StaffTwoFactor

MAX_CODE_ATTEMPTS = 5
LOCK_MINUTES = 15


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
    before = GuardianConsent.objects.filter(pk=consent.pk).values().first() if consent else None
    form = GuardianConsentForm(request.POST or None, instance=consent)
    if request.method == "POST" and form.is_valid():
        consent = form.save(commit=False)
        consent.student = request.user
        if needs_new_confirmation(before, consent):
            consent.reset_confirmation()
        consent.given_at, consent.revoked_at = timezone.now(), None
        consent.save()
        if consent.status == GuardianConsent.Status.PENDING:
            if sms.is_configured() and not consent.phone_verified_at:
                _send_phone_code(request, consent)
            messages.success(request, _("Thank you. Our team will call your guardian at %(phone)s to confirm. "
                                        "Messages and calls start after that.") % {"phone": consent.guardian_phone})
        else:
            messages.success(request, _("Thank you. Guardian consent saved."))
        return redirect("guardian_consent")
    return render(request, "accounts/guardian_consent.html", {
        "form": form, "consent": consent, "code_form": PhoneCodeForm(),
        "sms_step": bool(consent and sms.is_configured() and consent.status == GuardianConsent.Status.PENDING
                         and not consent.phone_verified_at),
    })


PROTECTIONS = ("female_teachers_only", "guardian_present_on_calls")


def needs_new_confirmation(before, consent):
    """Adding a protection keeps the confirmation; anything else that changes needs the guardian again."""
    if before is None or before["revoked_at"] is not None or before["status"] != GuardianConsent.Status.CONFIRMED:
        return True
    changed = any(before[f] != getattr(consent, f) for f in ("guardian_name", "relation", "guardian_phone"))
    removed_protection = any(before[f] and not getattr(consent, f) for f in PROTECTIONS)
    return changed or removed_protection


def _send_phone_code(request, consent):
    text = _("Taleem For All: your child asked to talk to teachers. If you agree, give them this code: %(code)s")
    try:
        if not sms.send_code(consent, text):
            messages.info(request, _("A code was sent less than a minute ago."))
    except Exception:  # noqa: BLE001 - the SMS provider failed; staff can still confirm by phone call
        messages.error(request, _("The SMS could not be sent. Our team will call your guardian instead."))


@require_POST
@login_required
def guardian_phone_code(request):
    consent = GuardianConsent.objects.filter(student=request.user, status=GuardianConsent.Status.PENDING).first()
    if consent is None or not sms.is_configured():
        raise PermissionDenied
    if request.POST.get("resend"):
        _send_phone_code(request, consent)
        return redirect("guardian_consent")
    form = PhoneCodeForm(request.POST)
    if form.is_valid() and sms.check_code(consent, form.cleaned_data["code"]):
        messages.success(request, _("Phone number checked. Our team will now call your guardian to confirm."))
    else:
        messages.error(request, _("Wrong or expired code."))
    return redirect("guardian_consent")


@require_POST
@login_required
def revoke_guardian_consent(request):
    from messaging.calls import end_calls
    from messaging.models import Call

    GuardianConsent.objects.filter(student=request.user, revoked_at__isnull=True).update(revoked_at=timezone.now())
    end_calls(Call.objects.filter(conversation__student=request.user))
    messages.success(request, _("Consent withdrawn. Teachers can no longer message or call this child."))
    return redirect("guardian_consent")


@login_required
def two_factor(request):
    """Enter the authenticator code. Required after every login for staff and anyone with permissions.

    The secret is never shown in the browser: an administrator enrols the phone with
    `manage.py two_factor_setup <username>`, so a stolen password alone cannot enrol a new device.
    """
    if not request.user.requires_two_factor:
        raise PermissionDenied
    next_url = request.POST.get("next") or request.GET.get("next") or "/admin/"
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = "/admin/"
    form = TwoFactorForm(request.POST or None)
    if not StaffTwoFactor.objects.filter(user=request.user).exists():
        return render(request, "accounts/two_factor.html", {"form": None, "not_enrolled": True})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            device = StaffTwoFactor.objects.select_for_update().get(user=request.user)
            now = timezone.now()
            if device.locked_until and device.locked_until > now:
                locked = True
            else:
                locked = False
                step = totp.matching_step(device.secret, form.cleaned_data["code"], device.last_step)
                if step is not None:
                    device.last_step, device.failed_attempts, device.locked_until = step, 0, None
                    device.confirmed_at = device.confirmed_at or now
                    device.save(update_fields=["last_step", "failed_attempts", "locked_until", "confirmed_at"])
                    request.session[SESSION_KEY] = True
                    return redirect(next_url)
                device.failed_attempts += 1
                if device.failed_attempts >= MAX_CODE_ATTEMPTS:
                    device.failed_attempts = 0
                    device.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                    locked = True
                device.save(update_fields=["failed_attempts", "locked_until"])
        if locked:
            logout(request)
            messages.error(request, _("Too many wrong codes. Try again in %(minutes)s minutes.") % {"minutes": LOCK_MINUTES})
            return redirect("login")
        form.add_error("code", _("Wrong or expired code."))
    return render(request, "accounts/two_factor.html", {"form": form, "next": next_url})
