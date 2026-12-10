from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0051_employer_visibility_link')]
    operations=[
        migrations.AddField('profile','resume_experience',models.JSONField(default=list,blank=True)),
        migrations.AddField('profile','resume_education',models.JSONField(default=list,blank=True)),
        migrations.AddField('profile','resume_projects',models.JSONField(default=list,blank=True)),
        migrations.AddField('profile','desired_salary',models.PositiveIntegerField(null=True,blank=True)),
        migrations.CreateModel(name='ResumeDraft',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('profile_revision',models.PositiveBigIntegerField(default=0)),
            ('revision',models.PositiveBigIntegerField(default=1)),
            ('step',models.PositiveSmallIntegerField(default=1)),
            ('data',models.JSONField(default=dict)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('member',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ],options={'constraints':[models.CheckConstraint(condition=models.Q(step__gte=1,step__lte=5),name='valid_resume_step')]}),
    ]
