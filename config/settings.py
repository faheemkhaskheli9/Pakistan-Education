import os
from pathlib import Path

from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DEBUG", "1") == "1"
# development | staging | production. Staging shows a banner and is hidden from search engines.
ENVIRONMENT = os.environ.get("ENVIRONMENT", "development")
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "courses",
    "earnings",
    "videos",
    "teachers",
    "messaging",
    "learning",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.StaffTwoFactorMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.StagingMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "courses.context_processors.platform",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 6}},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "home"

# Interface languages. Course content can be in any language in courses.choices.LANGUAGES.
LANGUAGE_CODE = "ur"
LANGUAGES = [("ur", _("Urdu")), ("en", _("English"))]
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_I18N = True
TIME_ZONE = "Asia/Karachi"
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
# CNIC, credentials, intro videos and messages. Never served as public media.
PRIVATE_MEDIA_ROOT = Path(os.environ.get("PRIVATE_MEDIA_ROOT", BASE_DIR / "private_media"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Platform economics (PKR) ---
# Paid to a teacher from sponsor funds each time a student completes a course.
COMPLETION_REWARD_PKR = int(os.environ.get("COMPLETION_REWARD_PKR", "150"))
# Paid to a teacher once per recorded video lesson, after an admin approves it.
VIDEO_LESSON_REWARD_PKR = int(os.environ.get("VIDEO_LESSON_REWARD_PKR", "300"))
MAX_VIDEO_UPLOAD_MB = int(os.environ.get("MAX_VIDEO_UPLOAD_MB", "300"))
# A course needs at least this many lessons before completions earn rewards.
MIN_LESSONS_FOR_REWARD = int(os.environ.get("MIN_LESSONS_FOR_REWARD", "3"))
# Teacher's share of a paid course sale; the rest funds the platform.
TEACHER_SALE_SHARE = float(os.environ.get("TEACHER_SALE_SHARE", "0.8"))
MIN_PAYOUT_PKR = int(os.environ.get("MIN_PAYOUT_PKR", "500"))
# Shown to students paying for a course (JazzCash / Easypaisa account).
PAYMENT_ACCOUNT_INFO = os.environ.get("PAYMENT_ACCOUNT_INFO", "JazzCash / Easypaisa: 03XX-XXXXXXX")

# --- Video publishing (runs after manual review; see README "Video publishing") ---
# Public address of this site, linked from video descriptions.
SITE_URL = os.environ.get("SITE_URL", "")

# YouTube Data API (OAuth client of the platform's channel). Get the refresh token with `manage.py youtube_auth`.
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "")
YOUTUBE_PRIVACY = os.environ.get("YOUTUBE_PRIVACY", "public")  # public | unlisted | private
YOUTUBE_MADE_FOR_KIDS = os.environ.get("YOUTUBE_MADE_FOR_KIDS", "1") == "1"

# Vimeo personal access token with "upload" scope.
VIMEO_ACCESS_TOKEN = os.environ.get("VIMEO_ACCESS_TOKEN", "")
VIMEO_PRIVACY = os.environ.get("VIMEO_PRIVACY", "anybody")  # anybody | unlisted | nobody

# Internet Archive S3-style keys (https://archive.org/account/s3.php).
ARCHIVE_ORG_ACCESS_KEY = os.environ.get("ARCHIVE_ORG_ACCESS_KEY", "")
ARCHIVE_ORG_SECRET_KEY = os.environ.get("ARCHIVE_ORG_SECRET_KEY", "")
ARCHIVE_ORG_COLLECTION = os.environ.get("ARCHIVE_ORG_COLLECTION", "opensource_movies")
ARCHIVE_ORG_PREFIX = os.environ.get("ARCHIVE_ORG_PREFIX", "taleem-for-all")

# Facebook Page (Graph API). Use a long-lived Page access token with pages_manage_posts / publish_video.
FACEBOOK_GRAPH_VERSION = os.environ.get("FACEBOOK_GRAPH_VERSION", "v24.0")
FACEBOOK_PAGE_ID = os.environ.get("FACEBOOK_PAGE_ID", "")
FACEBOOK_PAGE_ACCESS_TOKEN = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "")

# Instagram Business/Creator account linked to the Page (instagram_content_publish permission).
INSTAGRAM_USER_ID = os.environ.get("INSTAGRAM_USER_ID", "")
INSTAGRAM_ACCESS_TOKEN = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "")  # defaults to the Page token

# TikTok Content Posting API (video.publish scope). The refresh token rotates and is then kept in the database.
TIKTOK_CLIENT_KEY = os.environ.get("TIKTOK_CLIENT_KEY", "")
TIKTOK_CLIENT_SECRET = os.environ.get("TIKTOK_CLIENT_SECRET", "")
TIKTOK_REFRESH_TOKEN = os.environ.get("TIKTOK_REFRESH_TOKEN", "")
TIKTOK_PRIVACY = os.environ.get("TIKTOK_PRIVACY", "PUBLIC_TO_EVERYONE")

# Dailymotion private API key.
DAILYMOTION_CLIENT_ID = os.environ.get("DAILYMOTION_CLIENT_ID", "")
DAILYMOTION_CLIENT_SECRET = os.environ.get("DAILYMOTION_CLIENT_SECRET", "")
DAILYMOTION_CHANNEL_ID = os.environ.get("DAILYMOTION_CHANNEL_ID", "")
DAILYMOTION_API_URL = os.environ.get("DAILYMOTION_API_URL", "https://partner.api.dailymotion.com/rest")
DAILYMOTION_TOKEN_URL = os.environ.get("DAILYMOTION_TOKEN_URL", "https://partner.api.dailymotion.com/oauth/v1/token")

# How long to wait for Instagram/TikTok to process an upload before retrying later.
SOCIAL_PROCESSING_TIMEOUT = int(os.environ.get("SOCIAL_PROCESSING_TIMEOUT", "900"))

# Private backup in any S3-compatible storage (AWS S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO).
BACKUP_S3_BUCKET = os.environ.get("BACKUP_S3_BUCKET", "")
BACKUP_S3_ENDPOINT_URL = os.environ.get("BACKUP_S3_ENDPOINT_URL", "")
BACKUP_S3_REGION = os.environ.get("BACKUP_S3_REGION", "")
BACKUP_S3_ACCESS_KEY_ID = os.environ.get("BACKUP_S3_ACCESS_KEY_ID", "")
BACKUP_S3_SECRET_ACCESS_KEY = os.environ.get("BACKUP_S3_SECRET_ACCESS_KEY", "")
BACKUP_S3_PREFIX = os.environ.get("BACKUP_S3_PREFIX", "lesson-videos")

# --- Teacher onboarding ---
INTRO_VIDEO_MIN_SECONDS = 5 * 60
INTRO_VIDEO_MAX_SECONDS = 10 * 60
MAX_DOCUMENT_UPLOAD_MB = int(os.environ.get("MAX_DOCUMENT_UPLOAD_MB", "10"))

# --- Messaging and calls (all recorded for safety review) ---
MAX_MESSAGE_MEDIA_MB = int(os.environ.get("MAX_MESSAGE_MEDIA_MB", "50"))
# LiveKit (open-source WebRTC server, self-hosted or LiveKit Cloud) for live audio/video calls.
LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "")  # wss://your-livekit-host
LIVEKIT_API_KEY = os.environ.get("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.environ.get("LIVEKIT_API_SECRET", "")
CALL_MAX_MINUTES = int(os.environ.get("CALL_MAX_MINUTES", "60"))
# Call recordings are written by LiveKit to the backup bucket (BACKUP_S3_*) under this prefix.
CALL_RECORDING_PREFIX = os.environ.get("CALL_RECORDING_PREFIX", "call-recordings")

CALL_HOURS_START = int(os.environ.get("CALL_HOURS_START", "8"))  # calls allowed from 08:00 ...
CALL_HOURS_END = int(os.environ.get("CALL_HOURS_END", "20"))  # ... until 20:00 (Pakistan time)

# --- Safeguarding ---
# Students younger than this (or of unknown age) need a guardian's consent to message or call teachers.
GUARDIAN_CONSENT_UNDER_AGE = int(os.environ.get("GUARDIAN_CONSENT_UNDER_AGE", "18"))
# Police character certificates are valid for 2 years.
POLICE_CERTIFICATE_VALID_DAYS = int(os.environ.get("POLICE_CERTIFICATE_VALID_DAYS", "730"))
# Reported messages must be reviewed within this many hours.
SAFEGUARDING_REVIEW_HOURS = int(os.environ.get("SAFEGUARDING_REVIEW_HOURS", "24"))
# Optional SMS code to the guardian's phone: dotted path of send(phone, text), e.g. "accounts.sms.console_backend".
SMS_BACKEND = os.environ.get("SMS_BACKEND", "")
# Guardian numbers used for more children than this are highlighted for review.
GUARDIAN_PHONE_REVIEW_LIMIT = int(os.environ.get("GUARDIAN_PHONE_REVIEW_LIMIT", "4"))
# Messages and call recordings are deleted after this many days (`manage.py purge_old_messages`), except reported ones.
MESSAGE_RETENTION_DAYS = int(os.environ.get("MESSAGE_RETENTION_DAYS", "730"))
# Rejected or suspended teachers can appeal within this many days; a different reviewer decides.
APPEAL_WINDOW_DAYS = int(os.environ.get("APPEAL_WINDOW_DAYS", "30"))
# Encryption at rest for CNIC numbers and identity documents. Comma-separated Fernet keys, newest first
# (python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())").
# Without keys, one is derived from SECRET_KEY (development only). Never change ENCRYPTION_INDEX_KEY once set.
ENCRYPTION_KEYS = [k for k in os.environ.get("ENCRYPTION_KEYS", "").split(",") if k.strip()]
ENCRYPTION_INDEX_KEY = os.environ.get("ENCRYPTION_INDEX_KEY", "")
# Staff must enter an authenticator app code after logging in.
STAFF_2FA_REQUIRED = os.environ.get("STAFF_2FA_REQUIRED", "1") == "1"
TWO_FACTOR_ISSUER = os.environ.get("TWO_FACTOR_ISSUER", "Taleem For All")
# Shown on the legal pages; change when the texts change.
LEGAL_VERSION = os.environ.get("LEGAL_VERSION", "2026-11")

# --- Learning quality ---
QUIZ_PASS_PERCENT = int(os.environ.get("QUIZ_PASS_PERCENT", "70"))
MAX_QUIZ_MEDIA_MB = int(os.environ.get("MAX_QUIZ_MEDIA_MB", "5"))
# Teachers whose courses average below this many stars (with at least RATING_REREVIEW_MIN_COUNT ratings) are re-reviewed.
RATING_REREVIEW_BELOW = float(os.environ.get("RATING_REREVIEW_BELOW", "3.0"))
RATING_REREVIEW_MIN_COUNT = int(os.environ.get("RATING_REREVIEW_MIN_COUNT", "5"))
