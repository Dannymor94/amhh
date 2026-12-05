from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0040_handover_credential_binding')]
    operations=[
        migrations.AddField('member','support_release',models.BooleanField(default=False)),
        migrations.AddField('tickethandoff','automatic',models.BooleanField(default=False)),
    ]
