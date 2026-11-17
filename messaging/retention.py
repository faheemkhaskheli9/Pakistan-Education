"""Data retention: messages and call recordings are deleted after MESSAGE_RETENTION_DAYS (2 years).

Conversations with a safeguarding report are kept (legal hold) until staff close and delete them.
"""
from datetime import timedelta

import boto3
from django.conf import settings
from django.utils import timezone

from .models import Call, Conversation, Message


def backup_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.BACKUP_S3_ENDPOINT_URL or None,
        region_name=settings.BACKUP_S3_REGION or None,
        aws_access_key_id=settings.BACKUP_S3_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.BACKUP_S3_SECRET_ACCESS_KEY or None,
    )


def held_conversations():
    return Conversation.objects.filter(messages__cases__isnull=False).values("pk").distinct()


def expired(now=None):
    cutoff = (now or timezone.now()) - timedelta(days=settings.MESSAGE_RETENTION_DAYS)
    held = held_conversations()
    messages = Message.objects.filter(created_at__lt=cutoff).exclude(conversation__in=held)
    calls = Call.objects.filter(started_at__lt=cutoff, ended_at__isnull=False).exclude(conversation__in=held)
    return messages, calls


def purge(now=None, dry_run=False, client=None):
    """Delete expired messages (with their files) and calls (with their recordings). Returns (messages, calls)."""
    messages, calls = expired(now)
    if dry_run:
        return messages.count(), calls.count()
    deleted_calls = 0
    if calls.exists() and settings.BACKUP_S3_BUCKET:
        client = client or backup_client()
    for call in calls:
        if settings.BACKUP_S3_BUCKET:
            try:
                client.delete_object(Bucket=settings.BACKUP_S3_BUCKET, Key=call.recording_path)
            except Exception:  # noqa: BLE001 - keep the row and try again on the next run
                continue
        call.delete()
        deleted_calls += 1
    for message in messages.exclude(media=""):
        message.media.delete(save=False)
    _total, by_model = messages.delete()
    return by_model.get("messaging.Message", 0), deleted_calls
