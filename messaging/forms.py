from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Message


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ("text", "media")
        widgets = {
            "text": forms.Textarea(attrs={"rows": 2}),
            "media": forms.ClearableFileInput(attrs={"accept": "audio/*,video/*"}),
        }

    def clean(self):
        data = super().clean()
        if not data.get("text", "").strip() and not data.get("media"):
            raise forms.ValidationError(_("Write a message or record a voice/video message."))
        return data


class ReportForm(forms.Form):
    reason = forms.CharField(max_length=255, required=False)
