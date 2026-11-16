from django.urls import path

from . import views

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("with/<int:user_id>/", views.start, name="start_conversation"),
    path("<int:pk>/", views.conversation, name="conversation"),
    path("<int:pk>/call/", views.start_call, name="start_call"),
    path("message/<int:pk>/report/", views.report, name="report_message"),
    path("call/<int:pk>/", views.call, name="call"),
    path("call/<int:pk>/end/", views.end_call, name="end_call"),
    path("call/<int:pk>/recording/", views.call_recording, name="call_recording"),
]
