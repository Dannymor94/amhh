from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0027_privacy_minimization')]
    operations=[
        migrations.AddField('listing','content_revision',models.PositiveBigIntegerField(default=0)),
        migrations.AddField('application','listing_content_revision',models.PositiveBigIntegerField(default=0)),
    ]
