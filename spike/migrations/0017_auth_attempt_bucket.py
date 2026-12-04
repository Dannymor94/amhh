from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0016_profile_revision')]
    operations=[migrations.CreateModel(name='AuthAttemptBucket',fields=[
        ('bucket',models.PositiveSmallIntegerField(primary_key=True,serialize=False)),
        ('window_started',models.DateTimeField()),
        ('failures',models.PositiveSmallIntegerField(default=0)),
    ])]
