import os
import tempfile

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible

from . import crypto


@deconstructible(path="config.storage.PrivateFileSystemStorage")
class PrivateFileSystemStorage(FileSystemStorage):
    """Files that must never be public (CNIC, credentials, messages). Served only by config.views.private_media.

    With encrypt=True, files are encrypted before they are written to disk. Encrypted files are always
    decrypted when opened, whichever instance opens them.
    """

    def __init__(self, encrypt=False):
        self.encrypt = encrypt
        super().__init__(base_url="/private/")

    @property
    def base_location(self):
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def _save(self, name, content):
        if self.encrypt:
            content.seek(0)
            data = b"".join(content.chunks())
            content = ContentFile(crypto.encrypt_file_bytes(data))
        return super()._save(name, content)

    def _open(self, name, mode="rb"):
        file = super()._open(name, mode)
        head = file.read(len(crypto.FILE_MAGIC))
        if head != crypto.FILE_MAGIC:
            file.seek(0)
            return file
        data = file.read()
        file.close()
        return ContentFile(crypto.decrypt(data), name=name)

    def encrypt_in_place(self, name):
        """Encrypt a file saved before encryption, or re-encrypt it with the newest key."""
        path = self.path(name)
        with open(path, "rb") as f:
            data = f.read()
        if crypto.is_encrypted_file(data):
            new = crypto.FILE_MAGIC + crypto.rotate(data[len(crypto.FILE_MAGIC):])
        else:
            new = crypto.encrypt_file_bytes(data)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(fd, "wb") as f:
            f.write(new)
        os.replace(tmp, path)


private_storage = PrivateFileSystemStorage()
# CNIC photos, credentials, police certificates and guardian consent forms.
encrypted_storage = PrivateFileSystemStorage(encrypt=True)
