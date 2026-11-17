from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

from .views import legal, private_media

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("accounts/", include("accounts.urls")),
    path("earnings/", include("earnings.urls")),
    path("teach/onboarding/", include("teachers.urls")),
    path("messages/", include("messaging.urls")),
    path("", include("learning.urls")),
    path("private/<path:path>", private_media, name="private_media"),
    path("legal/<slug:slug>/", legal, name="legal"),
    path(
        "sw.js",
        TemplateView.as_view(template_name="sw.js", content_type="application/javascript"),
        name="service_worker",
    ),
    path("", include("courses.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
