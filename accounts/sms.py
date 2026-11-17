"""Optional SMS step for guardian consent. Off until SMS_BACKEND is set.

SMS_BACKEND is the dotted path of a function `send(phone, text)` that raises on failure, for example a small
wrapper around a Pakistani bulk-SMS provider (Jazz, Telenor, Zong or an aggregator, with a registered sender name).
`accounts.sms.console_backend` only logs the message, for development.
"""
import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.module_loading import import_string

log = logging.getLogger(__name__)
CODE_VALID = timedelta(minutes=10)
RESEND_AFTER = timedelta(seconds=60)
MAX_ATTEMPTS = 5


def is_configured():
    return bool(settings.SMS_BACKEND)


def console_backend(phone, text):
    log.warning("SMS to %s: %s", phone, text)


def _hash(consent, code):
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"{consent.pk}:{consent.guardian_phone}:{code}".encode(), hashlib.sha256).hexdigest()


def send_code(consent, text_template):
    """Send a new 6-digit code to the guardian. Returns False if one was sent less than a minute ago."""
    now = timezone.now()
    if consent.phone_code_sent_at and now - consent.phone_code_sent_at < RESEND_AFTER:
        return False
    code = f"{secrets.randbelow(10 ** 6):06d}"
    import_string(settings.SMS_BACKEND)(consent.guardian_phone, text_template % {"code": code})
    consent.phone_code_hash, consent.phone_code_sent_at, consent.phone_code_attempts = _hash(consent, code), now, 0
    consent.save(update_fields=["phone_code_hash", "phone_code_sent_at", "phone_code_attempts"])
    return True


def check_code(consent, code):
    if not consent.phone_code_hash or consent.phone_code_attempts >= MAX_ATTEMPTS:
        return False
    if timezone.now() - consent.phone_code_sent_at > CODE_VALID:
        return False
    consent.phone_code_attempts += 1
    ok = hmac.compare_digest(consent.phone_code_hash, _hash(consent, "".join(c for c in code if c.isdigit())))
    if ok:
        consent.phone_verified_at, consent.phone_code_hash = timezone.now(), ""
    consent.save(update_fields=["phone_code_attempts", "phone_verified_at", "phone_code_hash"])
    return ok
