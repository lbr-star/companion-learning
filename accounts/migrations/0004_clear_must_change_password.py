from django.db import migrations


def clear_must_change_password(apps, schema_editor):
    account_profile = apps.get_model('accounts', 'AccountProfile')
    account_profile.objects.filter(must_change_password=True).update(
        must_change_password=False,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0003_miniprogramsession_wechatidentity'),
    ]

    operations = [
        migrations.RunPython(clear_must_change_password, migrations.RunPython.noop),
    ]
