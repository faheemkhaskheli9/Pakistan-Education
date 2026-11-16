from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import Call, Conversation, Message


def media_player(message):
    if not message.media:
        return ""
    tag = "audio" if message.kind == Message.Kind.AUDIO else "video"
    return format_html('<{} controls preload="none" src="{}" style="max-width:320px"></{}>', tag, message.media.url, tag)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    can_delete = False
    fields = ("created_at", "sender", "kind", "text", "player", "flagged", "flag_reason")
    readonly_fields = ("created_at", "sender", "kind", "text", "player", "flag_reason")

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Media")
    def player(self, obj):
        return media_player(obj)


class CallInline(admin.TabularInline):
    model = Call
    extra = 0
    can_delete = False
    fields = ("started_at", "ended_at", "kind", "started_by", "recording")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Recording")
    def recording(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">Play recording</a>', reverse("call_recording", args=[obj.pk]))


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Safety review of all teacher–student communication. Nothing here can be deleted by users."""

    list_display = ("teacher", "student", "created_at", "flagged_count")
    search_fields = ("teacher__username", "student__username", "messages__text")
    readonly_fields = ("teacher", "student")
    inlines = [MessageInline, CallInline]

    @admin.display(description="Reported messages")
    def flagged_count(self, obj):
        return obj.messages.filter(flagged=True).count()


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "conversation", "sender", "kind", "short_text", "flagged")
    list_filter = ("flagged", "kind")
    search_fields = ("text", "sender__username")
    readonly_fields = ("conversation", "sender", "kind", "text", "media", "player", "call", "created_at", "read_at", "flagged_by")
    fields = readonly_fields + ("flagged", "flag_reason")

    @admin.display(description="Text")
    def short_text(self, obj):
        return obj.text[:80]

    @admin.display(description="Media")
    def player(self, obj):
        return media_player(obj)
