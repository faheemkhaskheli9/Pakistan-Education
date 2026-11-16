from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from courses.views import teacher_required

from .forms import CredentialFormSet, TeacherProfileForm
from .models import TeacherProfile


def _profile(user):
    profile, _created = TeacherProfile.objects.get_or_create(user=user, defaults={"legal_name": user.get_full_name()})
    return profile


@teacher_required
def onboarding(request):
    profile = _profile(request.user)
    if not profile.is_editable or request.method != "POST":
        form = TeacherProfileForm(instance=profile)
        formset = CredentialFormSet(instance=profile)
    else:
        form = TeacherProfileForm(request.POST, request.FILES, instance=profile)
        formset = CredentialFormSet(request.POST, request.FILES, instance=profile)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            messages.success(request, _("Saved."))
            return redirect("teacher_onboarding")
    return render(request, "teachers/onboarding.html", {
        "profile": profile, "form": form, "formset": formset, "missing": profile.missing_items(),
        "min_seconds": 300, "max_seconds": 600,
    })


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
