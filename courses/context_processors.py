from django.conf import settings


def platform(request):
    return {"PAYMENT_ACCOUNT_INFO": settings.PAYMENT_ACCOUNT_INFO, "ENVIRONMENT": settings.ENVIRONMENT}
