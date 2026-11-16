from django import forms

from .models import Course, Enrollment, Lesson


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
        fields = ("order", "title", "body", "video_url", "audio")


class PaymentReferenceForm(forms.ModelForm):
    class Meta:
        model = Enrollment
        fields = ("payment_reference",)
