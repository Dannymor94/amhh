from django.db import migrations,models

def backfill(apps,schema_editor):
    Group=apps.get_model('spike','LearningGroup')
    Rules=apps.get_model('spike','AutomationRules')
    value=Rules.objects.filter(pk=1).values_list('group_min',flat=True).first()
    minimum=max(2,value if value is not None else 5)
    Group.objects.filter(capacity__gt=0).update(minimum=models.functions.Least(models.F('capacity'),models.Value(minimum)))

class Migration(migrations.Migration):
    dependencies=[('spike','0044_finance_review')]
    operations=[
        migrations.AddField('learninggroup','minimum',models.PositiveSmallIntegerField(default=0)),
        migrations.AddField('learninggroup','closure_reason',models.CharField(blank=True,default='',max_length=32)),
        migrations.RunPython(backfill,migrations.RunPython.noop),
        migrations.AddConstraint('learninggroup',models.CheckConstraint(condition=models.Q(capacity=0,minimum=0)|models.Q(capacity__gte=2,minimum__gte=2,minimum__lte=models.F('capacity')),name='valid_group_minimum')),
    ]
