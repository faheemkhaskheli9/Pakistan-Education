from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from courses.views import teacher_required

from .forms import AppealForm, CredentialFormSet, PoliceCertificateForm, TeacherProfileForm
from .models import TeacherProfile
from .services import open_decision


def _profile(user):
    profile, _created = TeacherProfile.objects.get_or_create(user=user, defaults={"legal_name": user.get_full_name()})
    return profile


@teacher_required
def onboarding(request):
    profile = _profile(request.user)
    police_form = PoliceCertificateForm(prefix="police", use_required_attribute=False)
    if not profile.is_editable or request.method != "POST":
        form = TeacherProfileForm(instance=profile)
        formset = CredentialFormSet(instance=profile)
    else:
        form = TeacherProfileForm(request.POST, request.FILES, instance=profile)
        formset = CredentialFormSet(request.POST, request.FILES, instance=profile)
        # Optional while preparing the profile; validated as soon as either field is filled in.
        wants_police = bool(request.FILES.get("police-document") or request.POST.get("police-issued_on"))
        if wants_police:
            police_form = PoliceCertificateForm(request.POST, request.FILES, prefix="police", use_required_attribute=False)
        if form.is_valid() and formset.is_valid() and (not wants_police or police_form.is_valid()):
            form.save()
            formset.save()
            if wants_police:
                _save_certificate(profile, police_form)
            messages.success(request, _("Saved."))
            return redirect("teacher_onboarding")
    return render(request, "teachers/onboarding.html", {
        "profile": profile, "form": form, "formset": formset, "police_form": police_form,
        "missing": profile.missing_items(), "min_seconds": 300, "max_seconds": 600,
        "certificates": profile.police_certificates.all(), "valid_certificate": profile.valid_police_certificate(),
        "can_appeal": open_decision(profile) is not None, "appeal_form": AppealForm(prefix="appeal"),
        "appeals": profile.appeals.all(),
    })


def _save_certificate(profile, form):
    # A new upload replaces any certificate still waiting for review.
    profile.police_certificates.filter(status="pending").delete()
    certificate = form.save(commit=False)
    certificate.profile = profile
    certificate.save()
    return certificate


@require_POST
@teacher_required
def police_certificate(request):
    """Renewal after verification: the new certificate is checked by a reviewer."""
    profile = _profile(request.user)
    if profile.status != TeacherProfile.Status.APPROVED:
        # Before verification the certificate is part of the profile, which is locked while under review.
        raise PermissionDenied
    form = PoliceCertificateForm(request.POST, request.FILES, prefix="police")
    if form.is_valid():
        _save_certificate(profile, form)
        messages.success(request, _("Certificate uploaded. Our team will check it."))
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("teacher_onboarding")


@require_POST
@teacher_required
def submit(request):
    profile = _profile(request.user)
    if profile.is_editable and not profile.missing_items():
        profile.status = TeacherProfile.Status.SUBMITTED
        profile.submitted_at = timezone.now()
        profile.save(update_fields=["status", "submitted_at"])
        messages.success(request, _("Submitted for review. We will contact you soon."))
    return redirect("teacher_onboarding")


@require_POST
@teacher_required
def social_consent(request):
    """Consent can be changed at any time, also after verification."""
    profile = _profile(request.user)
    profile.consent_social_media = request.POST.get("consent") == "1"
    profile.save(update_fields=["consent_social_media"])
    messages.success(request, _("Saved."))
    return redirect("teacher_onboarding")


@require_POST
@teacher_required
def appeal(request):
    """Rejected or suspended teachers can appeal once per decision, within APPEAL_WINDOW_DAYS."""
    profile = _profile(request.user)
    decision = open_decision(profile)
    if decision is None:
        raise PermissionDenied
    form = AppealForm(request.POST, request.FILES, prefix="appeal")
    if form.is_valid():
        appeal = form.save(commit=False)
        appeal.profile = profile
        appeal.kind, appeal.decision_at, appeal.original_reviewer = decision
        appeal.save()
        messages.success(request, _("Appeal sent. A different member of our team will review it."))
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("teacher_onboarding")
