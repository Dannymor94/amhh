from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0036_agreement_milestone')]
    operations=[
        migrations.AddField('learninggroup','capacity',models.PositiveSmallIntegerField(default=0)),
        migrations.AddField('learninggroup','start_on',models.DateField(blank=True,null=True)),
        migrations.AddField('learninggroup','end_on',models.DateField(blank=True,null=True)),
        migrations.AddField('learninggroup','schedule',models.CharField(blank=True,default='',max_length=240)),
        migrations.AddField('learninggroup','topic',models.CharField(blank=True,default='',max_length=120)),
        migrations.AddField('learninggroup','revision',models.PositiveIntegerField(default=1)),
        migrations.AddField('groupinterest','state',models.CharField(default='interested',max_length=24)),
        migrations.AddField('groupinterest','queued_at',models.DateTimeField(blank=True,null=True)),
        migrations.AddConstraint('learninggroup',models.CheckConstraint(condition=models.Q(capacity=0,start_on__isnull=True,end_on__isnull=True)|models.Q(capacity__gte=2,capacity__lte=100,start_on__isnull=False,end_on__isnull=False,end_on__gte=models.F('start_on')),name='valid_group_schedule')),
        migrations.AddConstraint('groupinterest',models.CheckConstraint(condition=models.Q(state__in=['interested','enrolled','waitlisted','withdrawn','attendance_offered','completed','attendance_declined']),name='valid_group_interest_state')),
    ]
