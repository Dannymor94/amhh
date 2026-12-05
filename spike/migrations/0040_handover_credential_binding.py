from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0039_content_appeal')]
    operations=[migrations.AddField('adminhandover','source_proof',models.CharField(max_length=64,blank=True,default=''))]
