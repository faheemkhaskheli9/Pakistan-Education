from django.urls import path

from . import views

urlpatterns = [
    path("", views.onboarding, name="teacher_onboarding"),
    path("submit/", views.submit, name="teacher_onboarding_submit"),
    path("social-consent/", views.social_consent, name="teacher_social_consent"),
]
