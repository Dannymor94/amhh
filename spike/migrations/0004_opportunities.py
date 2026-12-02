from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[('spike','0003_conversations')]
    operations=[
        migrations.AddField(model_name='listing',name='skills',field=models.ManyToManyField(blank=True,to='spike.skill')),
        migrations.AddField(model_name='profile',name='open_until',field=models.DateTimeField(blank=True,null=True)),
    ]
