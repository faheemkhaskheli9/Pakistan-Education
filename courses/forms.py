from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Course, Enrollment, Lesson, youtube_id


class CourseFilterForm(forms.Form):
    language = forms.ChoiceField(required=False)
    subject = forms.ChoiceField(required=False)
    level = forms.ChoiceField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("language", "subject", "level"):
            self.fields[name].choices = [("", "—")] + list(Course._meta.get_field(name).choices)


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ("title", "description", "language", "subject", "level", "price_pkr", "is_published")
        labels = {"is_published": _("Publish")}
        help_texts = {"is_published": _("The first time, our team reviews the course before children can see it.")}


class LessonForm(forms.ModelForm):
    class Meta:
        model = Lesson
        fields = (
            "order", "title", "body", "video_url", "video_file", "own_content_confirmed", "shows_child",
            "child_consent_form", "audio",
        )
        widgets = {
            "video_file": forms.ClearableFileInput(attrs={"accept": "video/*"}),
            "child_consent_form": forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"}),
        }

    def clean(self):
        data = super().clean()
        if data.get("video_file"):
            if not data.get("own_content_confirmed"):
                self.add_error("own_content_confirmed", _("Confirm that the video is your own work."))
            if data.get("shows_child") and not data.get("child_consent_form"):
                self.add_error("child_consent_form", _("Upload the signed consent form of the child's parent or guardian."))
        return data

    def clean_video_url(self):
        url = self.cleaned_data["video_url"]
        if url and "youtu" in url and not youtube_id(url):
            raise forms.ValidationError(_("This YouTube link is not valid."))
        return url


class PaymentReferenceForm(forms.ModelForm):
    class Meta:
        model = Enrollment
        fields = ("payment_reference",)
