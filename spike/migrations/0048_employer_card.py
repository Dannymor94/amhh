from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0047_reputation_consent')]
    operations=[
        migrations.AddField('profile','employer_name',models.CharField(max_length=120,blank=True,default='')),
        migrations.AddField('profile','employer_about',models.TextField(blank=True,default='')),
    ]
