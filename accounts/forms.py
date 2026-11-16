from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class SignupForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=[(User.Role.STUDENT, User.Role.STUDENT.label), (User.Role.TEACHER, User.Role.TEACHER.label)]
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "role", "phone", "district", "preferred_language")
