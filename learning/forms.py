from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Choice, CourseRating, Question

CHOICES = 4


class QuestionForm(forms.ModelForm):
    """A question with up to four answers; one is correct. Text or pictures (pictures help young children)."""

    correct = forms.TypedChoiceField(
        label=_("Correct answer"), coerce=int, widget=forms.RadioSelect,
        choices=[(i, str(i)) for i in range(1, CHOICES + 1)],
    )

    class Meta:
        model = Question
        fields = ("text", "image", "audio")
        widgets = {
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "audio": forms.ClearableFileInput(attrs={"accept": "audio/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for i in range(1, CHOICES + 1):
            self.fields[f"choice_{i}_text"] = forms.CharField(label=_("Answer %(n)s") % {"n": i}, max_length=200, required=False)
            self.fields[f"choice_{i}_image"] = forms.FileField(
                label=_("Answer %(n)s picture") % {"n": i}, required=False,
                widget=forms.ClearableFileInput(attrs={"accept": "image/*"}),
            )

    def answer_fields(self):
        return [(self[f"choice_{i}_text"], self[f"choice_{i}_image"]) for i in range(1, CHOICES + 1)]

    def clean(self):
        data = super().clean()
        if not (data.get("text") or data.get("image") or data.get("audio")):
            raise forms.ValidationError(_("Write the question, or add a picture or a spoken question."))
        filled = [i for i in range(1, CHOICES + 1) if data.get(f"choice_{i}_text") or data.get(f"choice_{i}_image")]
        if len(filled) < 2:
            raise forms.ValidationError(_("Give at least two answers."))
        if data.get("correct") not in filled:
            self.add_error("correct", _("Choose which of the filled answers is correct."))
        for i in filled:
            image = data.get(f"choice_{i}_image")
            if image:
                for validator in Choice._meta.get_field("image").validators:
                    try:
                        validator(image)
                    except forms.ValidationError as error:
                        self.add_error(f"choice_{i}_image", error)
        return data

    def save_with_choices(self, course, lesson):
        question = self.save(commit=False)
        question.course, question.lesson = course, lesson
        question.order = Question.objects.filter(course=course, lesson=lesson).count() + 1
        question.save()
        for i in range(1, CHOICES + 1):
            text, image = self.cleaned_data.get(f"choice_{i}_text"), self.cleaned_data.get(f"choice_{i}_image")
            if text or image:
                Choice.objects.create(question=question, text=text or "", image=image or "", is_correct=i == self.cleaned_data["correct"])
        return question


class RatingForm(forms.ModelForm):
    stars = forms.TypedChoiceField(
        label=_("How good is this course?"), coerce=int, widget=forms.RadioSelect,
        choices=[(i, "★" * i) for i in range(5, 0, -1)],
    )

    class Meta:
        model = CourseRating
        fields = ("stars", "comment")
        widgets = {"comment": forms.Textarea(attrs={"rows": 2})}

