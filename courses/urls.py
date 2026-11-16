from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("courses/", views.course_list, name="course_list"),
    path("courses/<int:pk>/", views.course_detail, name="course_detail"),
    path("courses/<int:pk>/enroll/", views.enroll, name="enroll"),
    path("courses/<int:pk>/payment/", views.submit_payment, name="submit_payment"),
    path("lessons/<int:pk>/", views.lesson_detail, name="lesson_detail"),
    path("lessons/<int:pk>/complete/", views.complete_lesson, name="complete_lesson"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("teach/courses/new/", views.course_edit, name="course_create"),
    path("teach/courses/<int:pk>/edit/", views.course_edit, name="course_edit"),
    path("teach/courses/<int:course_pk>/lessons/new/", views.lesson_edit, name="lesson_create"),
    path("teach/lessons/<int:pk>/edit/", views.lesson_edit, name="lesson_edit"),
    path("teach/courses/<int:pk>/students/", views.course_students, name="course_students"),
]
