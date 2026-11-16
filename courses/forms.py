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


class LessonForm(forms.ModelForm):
    class Meta:
        model = Lesson
        fields = ("order", "title", "body", "video_url", "video_file", "audio")
        widgets = {"video_file": forms.ClearableFileInput(attrs={"accept": "video/*"})}

    def clean_video_url(self):
        url = self.cleaned_data["video_url"]
        if url and "youtu" in url and not youtube_id(url):
            raise forms.ValidationError(_("This YouTube link is not valid."))
        return url


class PaymentReferenceForm(forms.ModelForm):
    class Meta:
        model = Enrollment
        fields = ("payment_reference",)
