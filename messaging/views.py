import uuid

import boto3
from django.conf import settings
from django.contrib import messages as flash
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from teachers.services import suspend

from . import livekit
from .forms import MessageForm, ReportForm
from .models import Call, Conversation, Message, SafeguardingCase
from .rules import block_reason, call_block_reason, can_message


def _conversation_for(user, pk):
    conversation = get_object_or_404(Conversation.objects.select_related("teacher", "student"), pk=pk)
    if not conversation.has_participant(user):
        raise PermissionDenied
    return conversation


@login_required
def inbox(request):
    conversations = (
        Conversation.objects.filter(Q(teacher=request.user) | Q(student=request.user))
        .select_related("teacher", "student")
        .annotate(
            last_at=Max("messages__created_at"),
            unread=Count("messages", filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender=request.user)),
        )
        .order_by("-last_at")
    )
    return render(request, "messaging/inbox.html", {"conversations": conversations})


@login_required
def start(request, user_id):
    other = get_object_or_404(get_user_model(), pk=user_id)
    teacher, student = (request.user, other) if request.user.is_teacher else (other, request.user)
    reason = block_reason(teacher, student)
    if reason and request.user == student and student.needs_guardian_consent and not student.guardian_consent_active:
        flash.info(request, reason)
        return redirect("guardian_consent")
    if reason:
        raise PermissionDenied
    conversation, _created = Conversation.objects.get_or_create(teacher=teacher, student=student)
    return redirect("conversation", conversation.pk)


@login_required
def conversation(request, pk):
    conversation = _conversation_for(request.user, pk)
    reason = block_reason(conversation.teacher, conversation.student)
    allowed = reason is None
    form = MessageForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if not allowed:
            raise PermissionDenied
        if form.is_valid():
            message = form.save(commit=False)
            message.conversation, message.sender = conversation, request.user
            if message.media:
                upload_type = getattr(request.FILES.get("media"), "content_type", "")
                message.kind = Message.Kind.AUDIO if upload_type.startswith("audio/") else Message.Kind.VIDEO
            message.save()
            return redirect("conversation", pk)
    conversation.messages.filter(read_at__isnull=True).exclude(sender=request.user).update(read_at=timezone.now())
    active_call = next((c for c in conversation.calls.all()[:1] if c.is_active), None)
    return render(request, "messaging/conversation.html", {
        "conversation": conversation,
        "other": conversation.other(request.user),
        "thread": conversation.messages.select_related("sender", "call"),
        "form": form,
        "allowed": allowed,
        "block_reason": reason,
        "calls_enabled": livekit.is_configured(),
        "active_call": active_call,
    })


@require_POST
@login_required
def report(request, pk):
    message = get_object_or_404(Message, pk=pk)
    if not message.conversation.has_participant(request.user):
        raise PermissionDenied
    if message.sender_id == request.user.pk:
        raise PermissionDenied
    form = ReportForm(request.POST)
    form.is_valid()
    reason = form.cleaned_data.get("reason", "")
    severity = form.cleaned_data.get("severity") or SafeguardingCase.Severity.NORMAL
    message.flagged = True
    message.flag_reason = reason
    message.flagged_by = request.user
    message.save(update_fields=["flagged", "flag_reason", "flagged_by"])
    case = SafeguardingCase(
        message=message, reported_by=request.user, reported_user=message.sender, severity=severity, reason=reason
    )
    profile = getattr(message.sender, "teacher_profile", None)
    if severity == SafeguardingCase.Severity.SERIOUS and profile is not None:
        case.teacher_suspended = suspend(profile, f"Serious report on message {message.pk}: {reason}")
        _end_active_calls(message.conversation)
    case.save()
    flash.success(request, _("Thank you. Our safety team will review this message."))
    return redirect("conversation", message.conversation_id)


def _end_active_calls(conversation):
    for active in conversation.calls.filter(ended_at__isnull=True):
        active.ended_at = timezone.now()
        active.save(update_fields=["ended_at"])
        try:
            livekit.delete_room(active.room_name)
        except Exception:  # noqa: BLE001 - LiveKit may not be configured
            pass


@require_POST
@login_required
def start_call(request, pk):
    conversation = _conversation_for(request.user, pk)
    if not livekit.is_configured():
        raise PermissionDenied
    reason = call_block_reason(conversation.teacher, conversation.student)
    if reason:
        flash.error(request, reason)
        return redirect("conversation", pk)
    active = next((c for c in conversation.calls.all()[:1] if c.is_active), None)
    if active:
        return redirect("call", active.pk)
    kind = Call.Kind.VIDEO if request.POST.get("kind") == "video" else Call.Kind.AUDIO
    room = f"call-{conversation.pk}-{uuid.uuid4().hex[:12]}"
    extension = "mp4" if kind == Call.Kind.VIDEO else "ogg"
    recording_path = f"{settings.CALL_RECORDING_PREFIX}/{conversation.pk}/{room}.{extension}"
    try:
        livekit.create_recorded_room(room, recording_path, audio_only=kind == Call.Kind.AUDIO)
    except Exception:  # noqa: BLE001
        flash.error(request, _("The call could not be started. Please try again later."))
        return redirect("conversation", pk)
    call = Call.objects.create(
        conversation=conversation, started_by=request.user, kind=kind, room_name=room, recording_path=recording_path
    )
    Message.objects.create(conversation=conversation, sender=request.user, kind=Message.Kind.CALL, call=call)
    return redirect("call", call.pk)


@login_required
def call(request, pk):
    call = get_object_or_404(Call.objects.select_related("conversation"), pk=pk)
    if not call.conversation.has_participant(request.user):
        raise PermissionDenied
    if not call.is_active or not can_message(call.conversation.teacher, call.conversation.student):
        return redirect("conversation", call.conversation_id)
    return render(request, "messaging/call.html", {
        "call": call,
        "other": call.conversation.other(request.user),
        "livekit_url": settings.LIVEKIT_URL,
        "token": livekit.join_token(request.user, call.room_name),
    })


@require_POST
@login_required
def end_call(request, pk):
    call = get_object_or_404(Call, pk=pk)
    if not call.conversation.has_participant(request.user):
        raise PermissionDenied
    if call.ended_at is None:
        call.ended_at = timezone.now()
        call.save(update_fields=["ended_at"])
        try:
            livekit.delete_room(call.room_name)  # stops the recording and disconnects the other side
        except Exception:  # noqa: BLE001 - the room also closes by itself when empty
            pass
    return redirect("conversation", call.conversation_id)


@staff_member_required
def call_recording(request, pk):
    """Reviewers only: short-lived link to the call recording in the backup bucket."""
    if not request.user.has_perm("messaging.view_call"):
        raise PermissionDenied
    call = get_object_or_404(Call, pk=pk)
    client = boto3.client(
        "s3",
        endpoint_url=settings.BACKUP_S3_ENDPOINT_URL or None,
        region_name=settings.BACKUP_S3_REGION or None,
        aws_access_key_id=settings.BACKUP_S3_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.BACKUP_S3_SECRET_ACCESS_KEY or None,
    )
    url = client.generate_presigned_url(
        "get_object", Params={"Bucket": settings.BACKUP_S3_BUCKET, "Key": call.recording_path}, ExpiresIn=900
    )
    return redirect(url)
