from django.db import migrations


def gender_from_cnic(apps, schema_editor):
    """Profiles created before gender was asked: the last CNIC digit is even for women and odd for men."""
    TeacherProfile = apps.get_model("teachers", "TeacherProfile")
    for profile in TeacherProfile.objects.filter(gender="").exclude(cnic__isnull=True).exclude(cnic=""):
        profile.gender = "female" if int(profile.cnic[-1]) % 2 == 0 else "male"
        profile.save(update_fields=["gender"])


class Migration(migrations.Migration):
    dependencies = [("teachers", "0004_teacherprofile_status_before_suspension_and_more")]
    operations = [migrations.RunPython(gender_from_cnic, migrations.RunPython.noop)]
