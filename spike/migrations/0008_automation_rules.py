from django.db import migrations,models
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[('spike','0007_notifications')]
    operations=[
        migrations.AddField(model_name='member',name='support_until',field=models.DateTimeField(blank=True,null=True)),
        migrations.AddField(model_name='initiative',name='created_at',field=models.DateTimeField(default=django.utils.timezone.now)),
        migrations.CreateModel(name='AutomationRules',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('revision',models.PositiveIntegerField(default=0)),
            ('group_min',models.PositiveIntegerField(default=5)),
            ('ticket_capacity',models.PositiveIntegerField(default=20)),
            ('initiative_daily',models.PositiveIntegerField(default=5)),
            ('ticket_daily',models.PositiveIntegerField(default=20)),
            ('listing_days',models.PositiveIntegerField(default=30)),
            ('reminder_days',models.PositiveIntegerField(default=7)),
        ]),
    ]
