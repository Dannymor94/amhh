from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0026_notification_budget_index')]
    operations=[
        migrations.AddField('member','minimized_at',models.DateTimeField(blank=True,null=True)),
        migrations.AddConstraint('member',models.CheckConstraint(condition=models.Q(minimized_at__isnull=True)|models.Q(active=False,user__isnull=True,unit=0,role='member',support_until__isnull=True),name='minimized_member_is_inert')),
        migrations.RemoveConstraint('privacyrequest','valid_privacy_request_status'),
        migrations.AddConstraint('privacyrequest',models.CheckConstraint(condition=models.Q(status__in=['requested','acknowledged','cancelled','minimized']),name='valid_privacy_request_status')),
    ]
