import re
from datetime import timedelta

from django import forms
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from config.crypto import blind_index
from config.media import probe_duration

from .models import Appeal, Credential, PoliceCertificate, TeacherProfile


class TeacherProfileForm(forms.ModelForm):
    intro_video_seconds = forms.IntegerField(required=False, widget=forms.HiddenInput)
    accept_agreement = forms.BooleanField(
        required=False, label=_("I have read and accept the teacher agreement and the safeguarding code of conduct"),
    )

    class Meta:
        model = TeacherProfile
        fields = (
            "legal_name", "cnic", "gender", "cnic_front", "cnic_back", "years_experience", "bio", "intro_video",
            "consent_social_media",
        )
        widgets = {
            "cnic": forms.TextInput(attrs={"placeholder": "12345-1234567-1", "inputmode": "numeric"}),
            "cnic_front": forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"}),
            "cnic_back": forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"}),
            "intro_video": forms.ClearableFileInput(attrs={"accept": "video/*"}),
        }

    def clean_cnic(self):
        digits = re.sub(r"\D", "", self.cleaned_data.get("cnic") or "")
        if not digits:
            return None
        if len(digits) != 13:
            raise forms.ValidationError(_("CNIC must have 13 digits."))
        cnic = f"{digits[:5]}-{digits[5:12]}-{digits[12]}"
        # Stored encrypted, so uniqueness is checked on the keyed hash.
        if TeacherProfile.objects.filter(cnic_hash=blind_index(cnic)).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("A teacher with this CNIC number is already registered."))
        return cnic

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["accept_agreement"].initial = bool(self.instance.agreement_accepted_at)

    def clean(self):
        data = super().clean()
        cnic, gender = data.get("cnic"), data.get("gender")
        if cnic and gender:
            # The last CNIC digit is even for women and odd for men.
            expected = TeacherProfile.Gender.FEMALE if int(cnic[-1]) % 2 == 0 else TeacherProfile.Gender.MALE
            if gender != expected:
                self.add_error("gender", _("Gender does not match the CNIC number."))
        return data

    def clean_intro_video(self):
        video = self.cleaned_data.get("intro_video")
        if not video or "intro_video" not in self.changed_data:
            return video
        # Measure on the server when ffprobe is installed; otherwise use the length the browser reported.
        if hasattr(video, "temporary_file_path"):
            seconds = probe_duration(video.temporary_file_path())
        else:
            seconds = _probe_in_memory(video)
        if seconds is None:
            seconds = self.data.get("intro_video_seconds") or None
            seconds = int(seconds) if seconds and str(seconds).isdigit() else None
        if seconds is not None and not (settings.INTRO_VIDEO_MIN_SECONDS <= seconds <= settings.INTRO_VIDEO_MAX_SECONDS):
            raise forms.ValidationError(
                _("The video is %(min)s:%(sec)02d minutes long. It must be 5 to 10 minutes.")
                % {"min": seconds // 60, "sec": seconds % 60}
            )
        self.measured_seconds = seconds
        return video

    def save(self, commit=True):
        profile = super().save(commit=False)
        if "intro_video" in self.changed_data:
            profile.intro_video_seconds = getattr(self, "measured_seconds", None) if profile.intro_video else None
        if self.cleaned_data.get("accept_agreement"):
            profile.agreement_accepted_at = profile.agreement_accepted_at or timezone.now()
        else:
            profile.agreement_accepted_at = None
        if commit:
            profile.save()
        return profile


def _probe_in_memory(upload):
    import shutil
    import tempfile

    if not shutil.which("ffprobe"):
        return None
    with tempfile.NamedTemporaryFile(suffix=".video") as tmp:
        for chunk in upload.chunks():
            tmp.write(chunk)
        tmp.flush()
        upload.seek(0)
        return probe_duration(tmp.name)


CredentialFormSet = forms.inlineformset_factory(
    TeacherProfile, Credential,
    fields=("kind", "title", "institution", "year", "document"),
    extra=1, can_delete=True,
    widgets={"document": forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"})},
)


class PoliceCertificateForm(forms.ModelForm):
    class Meta:
        model = PoliceCertificate
        fields = ("document", "issued_on")
        widgets = {
            "document": forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"}),
            "issued_on": forms.DateInput(attrs={"type": "date"}),
        }

    def clean_issued_on(self):
        issued = self.cleaned_data["issued_on"]
        today = timezone.localdate()
        if issued > today:
            raise forms.ValidationError(_("The date of issue cannot be in the future."))
        if issued < today - timedelta(days=settings.POLICE_CERTIFICATE_VALID_DAYS):
            raise forms.ValidationError(_("This certificate is older than 2 years. Get a new one from your police station or Khidmat Markaz."))
        return issued


class AppealForm(forms.ModelForm):
    class Meta:
        model = Appeal
        fields = ("text", "document")
        widgets = {
            "text": forms.Textarea(attrs={"rows": 5}),
            "document": forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"}),
        }
