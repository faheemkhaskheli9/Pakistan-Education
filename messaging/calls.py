from django.utils import timezone

from . import livekit


def end_calls(calls):
    """End calls that are still open: mark them ended and close the LiveKit room (disconnects everyone)."""
    ended = 0
    for call in calls.filter(ended_at__isnull=True):
        call.ended_at = timezone.now()
        call.save(update_fields=["ended_at"])
        ended += 1
        if livekit.is_configured():
            try:
                livekit.delete_room(call.room_name)
            except Exception:  # noqa: BLE001 - the room also closes by itself when empty
                pass
    return ended
