from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0053_avatar')]
    operations=[
        migrations.AddField(model_name='supportticket',name='final_reply',field=models.TextField(blank=True,default='')),
        migrations.AddField(model_name='supportticket',name='replied_at',field=models.DateTimeField(null=True,blank=True)),
    ]
