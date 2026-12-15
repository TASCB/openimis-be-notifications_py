from django.db import migrations

CODE = 'case.update.tmu_review'
NEW = 'A household or member update approved by the TMO is waiting for the PCT Officer (HQ)'
OLD = 'A household or member update approved by the TMO is waiting for TMU'


def relabel(apps, schema_editor):
    apps.get_model('notifications', 'NotificationType').objects.filter(code=CODE).update(label=NEW)


def restore(apps, schema_editor):
    apps.get_model('notifications', 'NotificationType').objects.filter(code=CODE).update(label=OLD)


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0008_grievance_category'),
    ]

    operations = [migrations.RunPython(relabel, restore)]
