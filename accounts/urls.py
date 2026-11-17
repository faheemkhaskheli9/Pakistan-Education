from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("guardian/", views.guardian_consent, name="guardian_consent"),
    path("guardian/withdraw/", views.revoke_guardian_consent, name="revoke_guardian_consent"),
    path("guardian/phone-code/", views.guardian_phone_code, name="guardian_phone_code"),
    path("two-factor/", views.two_factor, name="two_factor"),
]
