import mimetypes

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.http import FileResponse, Http404

from .storage import private_storage


def _allowed(user, path):
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts) or "\\" in path:
        return False  # e.g. consents/1/../../teachers/2/cnic.jpg
    if len(parts) < 3 or not parts[1].isdigit():
        return False
    area, owner_id = parts[0], int(parts[1])
    if area == "teachers":
        return user.pk == owner_id or user.has_perm("teachers.view_teacherprofile")
    if area == "messages":
        from messaging.models import Conversation

        if user.has_perm("messaging.view_message"):
            return True
        return Conversation.objects.filter(pk=owner_id).filter(participant_filter(user)).exists()
    if area == "consents":
        return user.pk == owner_id or user.has_perm("courses.change_lesson")
    return False


def participant_filter(user):
    from django.db.models import Q

    return Q(teacher=user) | Q(student=user)


@login_required
def private_media(request, path):
    if not _allowed(request.user, path):
        raise PermissionDenied
    try:
        if not private_storage.exists(path):
            raise Http404
        file = private_storage.open(path, "rb")
    except SuspiciousFileOperation:
        raise Http404
    response = FileResponse(file, content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


LEGAL_PAGES = {"terms", "privacy", "safeguarding", "teacher-agreement", "child-consent"}


def legal(request, slug):
    from django.conf import settings
    from django.shortcuts import render

    if slug not in LEGAL_PAGES:
        raise Http404
    return render(request, f"legal/{slug}.html", {"LEGAL_VERSION": settings.LEGAL_VERSION})
