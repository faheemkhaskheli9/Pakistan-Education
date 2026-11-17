from django.contrib import admin, messages
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from teachers.services import suspend

from .models import Call, Conversation, Message, SafeguardingCase, ScreeningTerm
from .services import close_case


def media_player(message):
    if not message.media:
        return ""
    tag = "audio" if message.kind == Message.Kind.AUDIO else "video"
    return format_html('<{} controls preload="none" src="{}" style="max-width:320px"></{}>', tag, message.media.url, tag)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    can_delete = False
    fields = ("created_at", "sender", "kind", "text", "player", "screening", "flagged", "flag_reason")
    readonly_fields = ("created_at", "sender", "kind", "text", "player", "screening", "flag_reason")

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Media")
    def player(self, obj):
        return media_player(obj)


class CallInline(admin.TabularInline):
    model = Call
    extra = 0
    can_delete = False
    fields = ("started_at", "ended_at", "kind", "started_by", "guardian_required", "guardian_confirmed_at", "recording")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Recording")
    def recording(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">Play recording</a>', reverse("call_recording", args=[obj.pk]))


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Safety review of all teacher–student communication. Nothing here can be deleted by users."""

    list_display = ("teacher", "student", "created_at", "flagged_count", "screening_count")
    search_fields = ("teacher__username", "student__username", "messages__text")
    readonly_fields = ("teacher", "student")
    inlines = [MessageInline, CallInline]

    @admin.display(description="Reported messages")
    def flagged_count(self, obj):
        return obj.messages.filter(flagged=True).count()

    @admin.display(description="Screening to review")
    def screening_count(self, obj):
        return obj.messages.exclude(screening="").filter(screening_reviewed_at__isnull=True).count()


class ScreeningFilter(admin.SimpleListFilter):
    title = "automatic screening"
    parameter_name = "screening"

    def lookups(self, request, model_admin):
        return [("review", "Needs review"), ("reviewed", "Reviewed")] + list(ScreeningTerm.Category.choices)

    def queryset(self, request, queryset):
        value = self.value()
        if value == "review":
            return queryset.exclude(screening="").filter(screening_reviewed_at__isnull=True)
        if value == "reviewed":
            return queryset.filter(screening_reviewed_at__isnull=False)
        if value in ScreeningTerm.Category.values:
            return queryset.filter(screening__contains=value)
        return queryset


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    """Filter 'Automatic screening: Needs review' for messages with words that need a human look."""

    list_display = ("created_at", "conversation", "sender", "kind", "short_text", "screening", "flagged")
    list_filter = (ScreeningFilter, "flagged", "kind")
    search_fields = ("text", "sender__username")
    readonly_fields = (
        "conversation", "sender", "kind", "text", "media", "player", "call", "created_at", "read_at", "flagged_by",
        "screening", "screening_reviewed_at", "screening_reviewed_by",
    )
    fields = readonly_fields + ("flagged", "flag_reason")
    actions = ["mark_screening_reviewed", "open_case"]

    @admin.action(description="Screening reviewed: no concern")
    def mark_screening_reviewed(self, request, queryset):
        count = queryset.exclude(screening="").filter(screening_reviewed_at__isnull=True).update(
            screening_reviewed_at=timezone.now(), screening_reviewed_by=request.user
        )
        self.message_user(request, f"{count} message(s) marked as reviewed.", messages.SUCCESS)

    @admin.action(description="Open a safeguarding case about the sender")
    def open_case(self, request, queryset):
        count = 0
        for message in queryset.select_related("conversation"):
            if message.cases.filter(status__in=[SafeguardingCase.Status.OPEN, SafeguardingCase.Status.REFERRED]).exists():
                continue
            SafeguardingCase.objects.create(
                message=message, reported_by=request.user, reported_user=message.sender,
                reason=f"Opened by reviewer after screening: {message.screening or 'manual'}",
            )
            message.flagged, message.flagged_by = True, request.user
            message.screening_reviewed_at, message.screening_reviewed_by = timezone.now(), request.user
            message.save(update_fields=["flagged", "flagged_by", "screening_reviewed_at", "screening_reviewed_by"])
            count += 1
        self.message_user(request, f"{count} case(s) opened. Suspend the teacher from the case if needed.", messages.WARNING)

    @admin.display(description="Text")
    def short_text(self, obj):
        return obj.text[:80]

    @admin.display(description="Media")
    def player(self, obj):
        return media_player(obj)


@admin.register(SafeguardingCase)
class SafeguardingCaseAdmin(admin.ModelAdmin):
    """Every report. Serious ones first; review within SAFEGUARDING_REVIEW_HOURS (24 h)."""

    list_display = ("pk", "severity", "status", "reported_user", "reported_by", "opened_at", "due", "teacher_suspended")
    list_filter = ("status", "severity", "teacher_suspended")
    search_fields = ("reported_user__username", "reason", "referral_reference")
    readonly_fields = (
        "message_link", "message_text", "player", "reported_by", "reported_user", "severity", "reason",
        "teacher_suspended", "opened_at", "review_due_at", "closed_at", "handled_by",
    )
    fields = readonly_fields + ("status", "referred_to", "referral_reference", "notes")
    actions = ["uphold", "dismiss", "suspend_reported_teacher"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Review due")
    def due(self, obj):
        if obj.is_overdue:
            return format_html('<strong style="color:#b00">{} (overdue)</strong>', obj.review_due_at.strftime("%Y-%m-%d %H:%M"))
        return obj.review_due_at.strftime("%Y-%m-%d %H:%M")

    @admin.display(description="Conversation")
    def message_link(self, obj):
        url = reverse("admin:messaging_conversation_change", args=[obj.message.conversation_id])
        return format_html('<a href="{}">{}</a>', url, obj.message.conversation)

    @admin.display(description="Message")
    def message_text(self, obj):
        return obj.message.text

    @admin.display(description="Media")
    def player(self, obj):
        return media_player(obj.message)

    def save_model(self, request, obj, form, change):
        status_changed = "status" in form.changed_data
        super().save_model(request, obj, form, change)
        if status_changed:
            close_case(obj, obj.status, request.user)

    def _close(self, request, queryset, status):
        cases = list(queryset.filter(status__in=[SafeguardingCase.Status.OPEN, SafeguardingCase.Status.REFERRED]))
        for case in cases:
            close_case(case, status, request.user)
        return len(cases)

    @admin.action(description="Uphold (teacher stays suspended)")
    def uphold(self, request, queryset):
        self.message_user(request, f"{self._close(request, queryset, SafeguardingCase.Status.UPHELD)} case(s) upheld.", messages.WARNING)

    @admin.action(description="Not upheld: close and lift the suspension (if no other case keeps it)")
    def dismiss(self, request, queryset):
        count = self._close(request, queryset, SafeguardingCase.Status.DISMISSED)
        self.message_user(request, f"{count} case(s) closed.", messages.SUCCESS)

    @admin.action(description="Suspend the reported teacher")
    def suspend_reported_teacher(self, request, queryset):
        count = 0
        for case in queryset.select_related("reported_user"):
            profile = getattr(case.reported_user, "teacher_profile", None)
            if profile is not None and suspend(profile, f"Safeguarding case {case.pk}", by=request.user):
                case.teacher_suspended = True
                case.save(update_fields=["teacher_suspended"])
                count += 1
        self.message_user(request, f"{count} teacher(s) suspended.", messages.WARNING)


@admin.register(ScreeningTerm)
class ScreeningTermAdmin(admin.ModelAdmin):
    """Words and phrases (English, Roman Urdu, Urdu) that put new messages in the screening queue."""

    list_display = ("term", "category", "active")
    list_filter = ("category", "active")
    list_editable = ("active",)
    search_fields = ("term",)
