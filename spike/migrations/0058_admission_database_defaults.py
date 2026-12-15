from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0057_self_registration')]
    operations=[
        migrations.AlterField(model_name='member',name='registration_policy_version',field=models.CharField(max_length=64,blank=True,default='',db_default='')),
        migrations.AlterField(model_name='member',name='registration_policy_digest',field=models.CharField(max_length=64,blank=True,default='',db_default='')),
        migrations.AlterField(model_name='member',name='registration_adult_declared',field=models.BooleanField(default=False,db_default=False)),
        migrations.AlterField(model_name='invitation',name='admission_version',field=models.CharField(max_length=64,blank=True,default='',db_default='')),
        migrations.AlterField(model_name='invitation',name='admission_digest',field=models.CharField(max_length=64,blank=True,default='',db_default='')),
        migrations.AlterField(model_name='invitation',name='adult_declared',field=models.BooleanField(default=False,db_default=False)),
    ]
