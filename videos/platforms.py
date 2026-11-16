from .publishers import ArchiveOrgPublisher, S3BackupPublisher, VimeoPublisher, YouTubePublisher
from .social import DailymotionPublisher, FacebookPublisher, InstagramPublisher, TikTokPublisher

PUBLISHERS = {
    cls.platform: cls
    for cls in (
        YouTubePublisher, VimeoPublisher, DailymotionPublisher, ArchiveOrgPublisher,
        FacebookPublisher, InstagramPublisher, TikTokPublisher, S3BackupPublisher,
    )
}
# 13+ social apps: used only with the teacher's consent, never linked from children's lesson pages.
SOCIAL_PLATFORMS = {name for name, cls in PUBLISHERS.items() if getattr(cls, "social", False)}
