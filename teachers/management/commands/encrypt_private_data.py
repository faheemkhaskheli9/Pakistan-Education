from django.core.management.base import BaseCommand

from config.crypto import blind_index
from config.storage import PrivateFileSystemStorage
from courses.models import Lesson
from teachers.models import Appeal, Credential, PoliceCertificate, TeacherProfile

FILE_FIELDS = [
    (TeacherProfile, "cnic_front"), (TeacherProfile, "cnic_back"), (Credential, "document"),
    (PoliceCertificate, "document"), (Appeal, "document"), (Lesson, "child_consent_form"),
]


class Command(BaseCommand):
    help = (
        "Encrypt CNIC numbers and identity documents saved before encryption, and re-encrypt everything with the "
        "newest key in ENCRYPTION_KEYS. Run after upgrading and after adding a new key; then remove the old key."
    )

    def handle(self, *args, **options):
        profiles = 0
        for profile in TeacherProfile.objects.exclude(cnic__isnull=True).exclude(cnic=""):
            profile.cnic_hash = blind_index(profile.cnic)
            profile.save(update_fields=["cnic", "cnic_hash"])
            profiles += 1
        files = missing = 0
        for model, name in FILE_FIELDS:
            storage = model._meta.get_field(name).storage
            assert isinstance(storage, PrivateFileSystemStorage) and storage.encrypt, f"{model.__name__}.{name}"
            for value in model.objects.exclude(**{name: ""}).values_list(name, flat=True).iterator():
                if not storage.exists(value):
                    missing += 1
                    continue
                storage.encrypt_in_place(value)
                files += 1
        self.stdout.write(f"{profiles} CNIC number(s) and {files} file(s) encrypted with the newest key; {missing} file(s) missing.")
