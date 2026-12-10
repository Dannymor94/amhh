from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0046_professional_identity')]
    operations=[
        migrations.AddField('profile','reputation_opt_in',models.BooleanField(default=False)),
        migrations.AddField('review','aggregate_consent',models.BooleanField(default=False)),
    ]
