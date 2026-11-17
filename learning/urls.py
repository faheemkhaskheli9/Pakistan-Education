from django.urls import path

from . import views

urlpatterns = [
    path("teach/lessons/<int:lesson_pk>/quiz/", views.edit_questions, name="lesson_quiz_edit"),
    path("teach/courses/<int:course_pk>/test/", views.edit_questions, name="course_test_edit"),
    path("teach/questions/<int:pk>/delete/", views.delete_question, name="delete_question"),
    path("lessons/<int:pk>/quiz/", views.submit_lesson_quiz, name="submit_lesson_quiz"),
    path("courses/<int:pk>/test/", views.course_test, name="course_test"),
    path("courses/<int:pk>/rate/", views.rate_course, name="rate_course"),
]
