from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0055_feedback_nonce')]
    operations=[
        migrations.AddField(model_name='invitation',name='admission_version',field=models.CharField(max_length=64,blank=True,default='')),
        migrations.AddField(model_name='invitation',name='admission_digest',field=models.CharField(max_length=64,blank=True,default='')),
        migrations.AddField(model_name='invitation',name='adult_declared',field=models.BooleanField(default=False)),
        migrations.AddField(model_name='invitation',name='admission_at',field=models.DateTimeField(null=True,blank=True)),
    ]
