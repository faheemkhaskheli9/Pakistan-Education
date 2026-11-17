from django.db import migrations


def clear(apps, schema_editor):
    # An impossible year (e.g. 0) made a child count as an adult; unknown age needs guardian consent.
    apps.get_model("accounts", "User").objects.filter(birth_year__lt=1900).update(birth_year=None)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_stafftwofactor_failed_attempts_and_more")]
    operations = [migrations.RunPython(clear, migrations.RunPython.noop)]
