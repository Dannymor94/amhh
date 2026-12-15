from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0056_admission_evidence')]
    operations=[
        migrations.AddField(model_name='member',name='self_registered_at',field=models.DateTimeField(null=True,blank=True)),
        migrations.AddField(model_name='member',name='registration_reviewed_at',field=models.DateTimeField(null=True,blank=True)),
        migrations.AddField(model_name='member',name='registration_policy_version',field=models.CharField(max_length=64,blank=True,default='')),
        migrations.AddField(model_name='member',name='registration_policy_digest',field=models.CharField(max_length=64,blank=True,default='')),
        migrations.AddField(model_name='member',name='registration_adult_declared',field=models.BooleanField(default=False)),
    ]
