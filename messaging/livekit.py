"""Minimal LiveKit server API client: access tokens and rooms with automatic recording.

Every call room is created with auto-egress, so LiveKit records the whole call to the
backup bucket (BACKUP_S3_*) from the moment it starts. Docs: https://docs.livekit.io
"""
import base64
import hashlib
import hmac
import json
import time

import requests
from django.conf import settings


def is_configured():
    return bool(settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET and settings.BACKUP_S3_BUCKET)


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def access_token(identity, name="", video_grant=None, ttl=3600):
    """HS256 JWT in LiveKit's format."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {"iss": settings.LIVEKIT_API_KEY, "sub": identity, "name": name, "nbf": now - 10, "exp": now + ttl,
              "video": video_grant or {}}
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    signature = hmac.new(settings.LIVEKIT_API_SECRET.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(signature)}"


def join_token(user, room_name, ttl=None):
    ttl = ttl or settings.CALL_MAX_MINUTES * 60
    return access_token(
        identity=str(user.pk), name=user.get_full_name() or user.username, ttl=ttl,
        video_grant={"room": room_name, "roomJoin": True, "canPublish": True, "canSubscribe": True},
    )


def _api_url():
    return settings.LIVEKIT_URL.replace("wss://", "https://").replace("ws://", "http://").rstrip("/")


def _twirp(service, method, payload, session=None):
    token = access_token("server", video_grant={"roomCreate": True, "roomRecord": True, "roomAdmin": True}, ttl=600)
    response = (session or requests).post(
        f"{_api_url()}/twirp/livekit.{service}/{method}",
        json=payload, timeout=30,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    if response.status_code >= 400:
        raise RuntimeError(f"LiveKit {method} failed: HTTP {response.status_code} {response.text[:300]}")
    return response.json()


def create_recorded_room(room_name, recording_path, audio_only, session=None):
    s3 = {
        "bucket": settings.BACKUP_S3_BUCKET,
        "region": settings.BACKUP_S3_REGION,
        "endpoint": settings.BACKUP_S3_ENDPOINT_URL,
        "access_key": settings.BACKUP_S3_ACCESS_KEY_ID,
        "secret": settings.BACKUP_S3_SECRET_ACCESS_KEY,
        "force_path_style": bool(settings.BACKUP_S3_ENDPOINT_URL),
    }
    return _twirp("RoomService", "CreateRoom", {
        "name": room_name,
        "max_participants": 2,
        "empty_timeout": 300,
        "egress": {"room": {
            "room_name": room_name,
            "audio_only": audio_only,
            "file_outputs": [{"file_type": "OGG" if audio_only else "MP4", "filepath": recording_path, "s3": s3}],
        }},
    }, session)


def delete_room(room_name, session=None):
    return _twirp("RoomService", "DeleteRoom", {"room": room_name}, session)
