from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0023_initiative_review')]
    operations=[
        migrations.AddField('supportticket','escalated_at',models.DateTimeField(blank=True,null=True)),
        migrations.CreateModel(name='TicketAppeal',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('decision',models.CharField(max_length=20,blank=True,default='')),
            ('reason',models.TextField(blank=True,default='')),
            ('resolved_at',models.DateTimeField(blank=True,null=True)),
            ('source',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='submitted_appeal',to='spike.supportticket')),
            ('ticket',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='appeal_case',to='spike.supportticket')),
            ('reviewer',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ]),
        migrations.AddConstraint('ticketappeal',models.CheckConstraint(condition=models.Q(decision__in=['','upheld','review_needed']),name='valid_appeal_decision')),
    ]
