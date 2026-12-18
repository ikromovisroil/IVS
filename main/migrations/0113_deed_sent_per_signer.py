from django.db import migrations, models
from django.db.models import F


def copy_to_receiver(apps, schema_editor):
    """Avval bitta umumiy belgi edi: vakil (receiver) uchun ham xuddi shu qiymat."""
    Deed = apps.get_model("main", "Deed")
    Deed.objects.update(receiver_sent=F("sender_sent"), date_receiver_sent=F("date_sender_sent"))


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0112_backfill_structure_snapshots"),
    ]

    operations = [
        migrations.RenameField("deed", "sent_to_sign", "sender_sent"),
        migrations.RenameField("deed", "date_sent_sign", "date_sender_sent"),
        migrations.AddField(
            model_name="deed",
            name="receiver_sent",
            field=models.BooleanField(db_index=True, default=True),
        ),
        migrations.AddField(
            model_name="deed",
            name="date_receiver_sent",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(copy_to_receiver, migrations.RunPython.noop),
    ]
