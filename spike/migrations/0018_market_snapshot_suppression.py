from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0017_auth_attempt_bucket')]
    operations=[
        migrations.AddField('marketsnapshot','markets_suppressed',models.BooleanField(default=False)),
        migrations.AddField('marketsnapshot','profiles_suppressed',models.BooleanField(default=False)),
    ]
