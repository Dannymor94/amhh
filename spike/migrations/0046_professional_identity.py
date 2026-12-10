from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0045_group_lifecycle')]
    operations=[
        migrations.AddField('listing','company_name',models.CharField(max_length=120,blank=True,default='')),
        migrations.AddField('profile','display_name',models.CharField(max_length=120,blank=True,default='')),
        migrations.AddField('profile','education',models.TextField(blank=True,default='')),
        migrations.AddField('profile','portfolio',models.TextField(blank=True,default='')),
        migrations.AddField('profile','work_format',models.CharField(max_length=16,blank=True,default='')),
    ]
