from django.conf import settings


def platform(request):
    return {"PAYMENT_ACCOUNT_INFO": settings.PAYMENT_ACCOUNT_INFO, "ENVIRONMENT": settings.ENVIRONMENT,
            "QUIZ_PASS_PERCENT": settings.QUIZ_PASS_PERCENT, "APPEAL_WINDOW_DAYS": settings.APPEAL_WINDOW_DAYS}
