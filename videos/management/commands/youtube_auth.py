from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from videos.publishers import YouTubePublisher

SCOPE = "https://www.googleapis.com/auth/youtube.upload"


class Command(BaseCommand):
    help = (
        "One-time setup: sign in with the platform's YouTube channel and print YOUTUBE_REFRESH_TOKEN. "
        "Run on a computer with a browser; needs YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET."
    )

    def add_arguments(self, parser):
        parser.add_argument("--port", type=int, default=8090)

    def handle(self, *args, port, **options):
        if not (settings.YOUTUBE_CLIENT_ID and settings.YOUTUBE_CLIENT_SECRET):
            raise CommandError("Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET first.")
        redirect_uri = f"http://localhost:{port}/"
        auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": settings.YOUTUBE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
        })
        self.stdout.write(f"Open this link and sign in with the channel's Google account:\n\n{auth_url}\n")

        received = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.update({k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Done. You can close this tab.")

            def log_message(self, *args):
                pass

        HTTPServer(("localhost", port), Handler).handle_request()
        if "code" not in received:
            raise CommandError(f"Authorization failed: {received.get('error', 'no code received')}")
        response = requests.post(YouTubePublisher.token_url, timeout=30, data={
            "code": received["code"],
            "client_id": settings.YOUTUBE_CLIENT_ID,
            "client_secret": settings.YOUTUBE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        })
        token = response.json().get("refresh_token")
        if not token:
            raise CommandError(f"No refresh token returned: {response.text[:300]}")
        self.stdout.write(self.style.SUCCESS(f"\nYOUTUBE_REFRESH_TOKEN={token}\n\nStore it as a secret environment variable."))
