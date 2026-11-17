from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

SESSION_KEY = "staff_2fa_ok"


class StaffTwoFactorMiddleware:
    """Staff (and anyone with permissions) can see CNICs and recordings: they must pass an authenticator code
    after every login before any page works."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            settings.STAFF_2FA_REQUIRED
            and user is not None
            and user.is_authenticated
            and user.requires_two_factor
            and not request.session.get(SESSION_KEY)
            and not self._exempt(request.path)
        ):
            return redirect(f"{reverse('two_factor')}?next={request.get_full_path()}")
        return self.get_response(request)

    @staticmethod
    def _exempt(path):
        allowed = [reverse("two_factor"), reverse("logout"), reverse("admin:logout"), "/" + settings.STATIC_URL.lstrip("/"), "/i18n/"]
        return any(path.startswith(prefix) for prefix in allowed)
