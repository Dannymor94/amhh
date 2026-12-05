from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0038_ticket_handoff')]
    operations=[
        migrations.CreateModel(name='ContentAppeal',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('decision',models.CharField(blank=True,default='',max_length=16)),('reason',models.TextField(blank=True,default='')),
            ('resolved_at',models.DateTimeField(blank=True,null=True)),
            ('source',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.contentreport')),
            ('ticket',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.supportticket')),
            ('reviewer',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ]),
        migrations.AddConstraint('contentappeal',models.CheckConstraint(condition=models.Q(decision__in=['','upheld','restored']),name='valid_content_appeal_decision')),
    ]
