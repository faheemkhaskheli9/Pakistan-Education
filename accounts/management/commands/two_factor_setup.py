from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts import totp
from accounts.models import StaffTwoFactor


class Command(BaseCommand):
    help = "Create (or replace) the authenticator app key of a staff account and print it. Run on the server only."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        try:
            user = get_user_model().objects.get(username=username)
        except get_user_model().DoesNotExist:
            raise CommandError(f"No user {username!r}")
        secret = totp.new_secret()
        StaffTwoFactor.objects.update_or_create(
            user=user, defaults={"secret": secret, "confirmed_at": None, "last_step": 0, "failed_attempts": 0, "locked_until": None}
        )
        self.stdout.write(f"Setup key for {username} (add in the authenticator app as a time-based key):\n  {secret}")
        self.stdout.write(f"Or open: {totp.provisioning_uri(secret, username, settings.TWO_FACTOR_ISSUER)}")
        self.stdout.write("Give the key to the staff member in person. Any previous phone stops working.")
