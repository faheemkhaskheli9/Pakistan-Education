from django.core.management.base import BaseCommand
from django.db.models import Q

from messaging.calls import end_calls
from messaging.models import Call
from messaging.rules import call_block_reason, call_seconds_left


class Command(BaseCommand):
    help = "End calls that passed their maximum length, are outside call hours, or are no longer allowed. Run every minute."

    def handle(self, *args, **options):
        open_calls = Call.objects.filter(ended_at__isnull=True).select_related("conversation__teacher", "conversation__student")
        due = [
            c.pk for c in open_calls
            if call_seconds_left(c) == 0 or call_block_reason(c.conversation.teacher, c.conversation.student)
        ]
        ended = end_calls(Call.objects.filter(Q(pk__in=due)))
        self.stdout.write(f"{ended} call(s) ended.")
