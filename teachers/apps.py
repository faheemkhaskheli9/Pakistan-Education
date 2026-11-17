from django.apps import AppConfig


class TeachersConfig(AppConfig):
    name = "teachers"

    def ready(self):
        from . import checks  # noqa: F401
