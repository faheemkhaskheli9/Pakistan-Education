from django.conf import settings
from django.core.management.base import BaseCommand

from messaging.retention import purge


class Command(BaseCommand):
    help = "Delete messages and call recordings older than MESSAGE_RETENTION_DAYS, except reported conversations. Run daily."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only count what would be deleted.")

    def handle(self, *args, dry_run=False, **options):
        messages, calls = purge(dry_run=dry_run)
        verb = "would be deleted" if dry_run else "deleted"
        self.stdout.write(
            f"{messages} message(s) and {calls} call recording(s) {verb} "
            f"(older than {settings.MESSAGE_RETENTION_DAYS} days)."
        )
