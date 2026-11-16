import os
from pathlib import Path

from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DEBUG", "1") == "1"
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
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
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

# Private backup in any S3-compatible storage (AWS S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO).
BACKUP_S3_BUCKET = os.environ.get("BACKUP_S3_BUCKET", "")
BACKUP_S3_ENDPOINT_URL = os.environ.get("BACKUP_S3_ENDPOINT_URL", "")
BACKUP_S3_REGION = os.environ.get("BACKUP_S3_REGION", "")
BACKUP_S3_ACCESS_KEY_ID = os.environ.get("BACKUP_S3_ACCESS_KEY_ID", "")
BACKUP_S3_SECRET_ACCESS_KEY = os.environ.get("BACKUP_S3_SECRET_ACCESS_KEY", "")
BACKUP_S3_PREFIX = os.environ.get("BACKUP_S3_PREFIX", "lesson-videos")
