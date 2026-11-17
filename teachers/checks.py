from django.conf import settings
from django.core.checks import Error, register


@register()
def encryption_keys(app_configs, **kwargs):
    from cryptography.fernet import Fernet

    problems = []
    for key in settings.ENCRYPTION_KEYS:
        try:
            Fernet(key.strip().encode())
        except ValueError:
            problems.append(Error("ENCRYPTION_KEYS contains an invalid Fernet key.", id="teachers.E001"))
            break
    if settings.ENVIRONMENT != "development" and not (settings.ENCRYPTION_KEYS and settings.ENCRYPTION_INDEX_KEY):
        problems.append(Error(
            "ENCRYPTION_KEYS and ENCRYPTION_INDEX_KEY must be set outside development.",
            hint="Without them CNIC data is encrypted with a key derived from SECRET_KEY. See README, 'Encryption at rest'.",
            id="teachers.E002",
        ))
    return problems
