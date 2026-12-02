from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0008_automation_rules')]
    operations=[migrations.AddField(model_name='listing',name='reminded_revision',field=models.PositiveIntegerField(blank=True,null=True))]
