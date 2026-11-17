import uuid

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
from .forms import MessageForm
from .models import Call, Conversation, Message, SafeguardingCase
from .calls import end_calls
from .retention import backup_client
from .rules import (
    GUARDIAN_NEEDED, block_reason, call_block_reason, call_seconds_left, guardian_required, seconds_left_in_call_hours,
)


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
        "guardian_required": guardian_required(conversation.student),
    })


@require_POST
@login_required
def report(request, pk):
    message = get_object_or_404(Message.objects.select_related("conversation"), pk=pk)
    conversation = message.conversation
    if not conversation.has_participant(request.user):
        raise PermissionDenied
    # A call notice can be reported by either side (it is about the other person on the call).
    if message.kind == Message.Kind.CALL:
        reported_user = conversation.other(request.user)
    elif message.sender_id == request.user.pk:
        raise PermissionDenied
    else:
        reported_user = message.sender
    reason = request.POST.get("reason", "")[:255]
    severity = request.POST.get("severity")
    if severity not in SafeguardingCase.Severity.values:
        severity = SafeguardingCase.Severity.NORMAL
    message.flagged = True
    message.flag_reason = reason
    message.flagged_by = request.user
    message.save(update_fields=["flagged", "flag_reason", "flagged_by"])
    case = SafeguardingCase(
        message=message, reported_by=request.user, reported_user=reported_user, severity=severity, reason=reason
    )
    profile = getattr(reported_user, "teacher_profile", None)
    if severity == SafeguardingCase.Severity.SERIOUS and profile is not None and reported_user.pk == conversation.teacher_id:
        suspend(profile, f"Serious report on message {message.pk}: {reason}")
        # Also true when the teacher was already suspended: this case then keeps the suspension too.
        case.teacher_suspended = True
    case.save()
    flash.success(request, _("Thank you. Our safety team will review this message."))
    return redirect("conversation", message.conversation_id)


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
    required = guardian_required(conversation.student)
    is_student = request.user.pk == conversation.student_id
    if required and is_student and request.POST.get("guardian_present") != "1":
        flash.error(request, GUARDIAN_NEEDED)
        return redirect("conversation", pk)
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
        conversation=conversation, started_by=request.user, kind=kind, room_name=room, recording_path=recording_path,
        guardian_required=required, guardian_confirmed_at=timezone.now() if required and is_student else None,
    )
    Message.objects.create(conversation=conversation, sender=request.user, kind=Message.Kind.CALL, call=call)
    return redirect("call", call.pk)


@login_required
def call(request, pk):
    call = get_object_or_404(Call.objects.select_related("conversation"), pk=pk)
    if not call.conversation.has_participant(request.user):
        raise PermissionDenied
    if not call.is_active or call_block_reason(call.conversation.teacher, call.conversation.student):
        return redirect("conversation", call.conversation_id)
    if call.guardian_required and request.user.pk == call.conversation.student_id and call.guardian_confirmed_at is None:
        # The child confirms a guardian is with them before joining. Recorded on the call for reviewers.
        if request.method == "POST" and request.POST.get("guardian_present") == "1":
            call.guardian_confirmed_at = timezone.now()
            call.save(update_fields=["guardian_confirmed_at"])
            return redirect("call", call.pk)
        return render(request, "messaging/call_guardian.html", {"call": call, "other": call.conversation.other(request.user)})
    # The join token stops working when the call reaches its maximum length or call hours end.
    seconds = min(call_seconds_left(call), seconds_left_in_call_hours())
    return render(request, "messaging/call.html", {
        "call": call,
        "other": call.conversation.other(request.user),
        "livekit_url": settings.LIVEKIT_URL,
        "token": livekit.join_token(request.user, call.room_name, ttl=max(seconds, 1)),
    })


@require_POST
@login_required
def end_call(request, pk):
    call = get_object_or_404(Call, pk=pk)
    if not call.conversation.has_participant(request.user):
        raise PermissionDenied
    end_calls(Call.objects.filter(pk=call.pk))  # stops the recording and disconnects the other side
    return redirect("conversation", call.conversation_id)


@staff_member_required
def call_recording(request, pk):
    """Reviewers only: short-lived link to the call recording in the backup bucket."""
    if not request.user.has_perm("messaging.view_call"):
        raise PermissionDenied
    call = get_object_or_404(Call, pk=pk)
    url = backup_client().generate_presigned_url(
        "get_object", Params={"Bucket": settings.BACKUP_S3_BUCKET, "Key": call.recording_path}, ExpiresIn=900
    )
    return redirect(url)
