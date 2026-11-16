import re

from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from config.media import probe_duration

from .models import Credential, TeacherProfile


class TeacherProfileForm(forms.ModelForm):
    intro_video_seconds = forms.IntegerField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = TeacherProfile
        fields = (
            "legal_name", "cnic", "cnic_front", "cnic_back", "years_experience", "bio", "intro_video",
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
        return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"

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
