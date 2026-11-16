import time

from django.core.management.base import BaseCommand

from videos.services import enabled_platforms, process_due


class Command(BaseCommand):
    help = "Upload reviewed lesson videos to YouTube, other platforms and backup storage."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=10, help="Uploads per run.")
        parser.add_argument("--loop", action="store_true", help="Keep running, checking every --interval seconds.")
        parser.add_argument("--interval", type=int, default=60)

    def handle(self, *args, limit, loop, interval, **options):
        self.stdout.write(f"Enabled platforms: {', '.join(enabled_platforms()) or 'none'}")
        while True:
            for pub in process_due(limit=limit):
                self.stdout.write(f"{pub.get_status_display()}: {pub} {pub.url or pub.last_error[:200]}")
            if not loop:
                break
            time.sleep(interval)
