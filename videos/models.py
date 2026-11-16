from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class VideoPublication(models.Model):
    """One copy of an approved lesson video on an external platform or backup store."""

    class Platform(models.TextChoices):
        YOUTUBE = "youtube", "YouTube"
        VIMEO = "vimeo", "Vimeo"
        DAILYMOTION = "dailymotion", "Dailymotion"
        ARCHIVE_ORG = "archive_org", "Internet Archive"
        FACEBOOK = "facebook", "Facebook"
        INSTAGRAM = "instagram", "Instagram"
        TIKTOK = "tiktok", "TikTok"
        BACKUP = "backup", _("Private backup")

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        UPLOADING = "uploading", _("Uploading")
        PUBLISHED = "published", _("Published")
        FAILED = "failed", _("Failed")
        CANCELLED = "cancelled", _("Cancelled")

    lesson = models.ForeignKey("courses.Lesson", on_delete=models.CASCADE, related_name="publications")
    platform = models.CharField(max_length=20, choices=Platform.choices)
    # The lesson's video file at review time; a replaced video gets new publications.
    source_file = models.CharField(max_length=255)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    external_id = models.CharField(max_length=255, blank=True)
    url = models.CharField(max_length=500, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(default=timezone.now)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["lesson", "platform"]
        constraints = [
            models.UniqueConstraint(fields=["lesson", "platform", "source_file"], name="one_publication_per_file")
        ]

    def __str__(self):
        return f"{self.lesson} on {self.get_platform_display()}"

    @property
    def embed_url(self):
        if self.status != self.Status.PUBLISHED or not self.external_id:
            return ""
        return {
            self.Platform.YOUTUBE: f"https://www.youtube-nocookie.com/embed/{self.external_id}?rel=0",
            self.Platform.VIMEO: f"https://player.vimeo.com/video/{self.external_id}",
            self.Platform.DAILYMOTION: f"https://www.dailymotion.com/embed/video/{self.external_id}",
            self.Platform.ARCHIVE_ORG: f"https://archive.org/embed/{self.external_id}",
        }.get(self.platform, "")


class PlatformToken(models.Model):
    """OAuth tokens that rotate (e.g. TikTok), so they cannot live only in environment variables."""

    platform = models.CharField(max_length=20, unique=True)
    access_token = models.TextField(blank=True)
    refresh_token = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.platform
