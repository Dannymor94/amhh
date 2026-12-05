from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0037_managed_learning_groups')]
    operations=[
        migrations.CreateModel(name='TicketHandoff',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('reason',models.CharField(max_length=1000)),('created_at',models.DateTimeField(auto_now_add=True)),
            ('ticket',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.supportticket')),
            ('source',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('target',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('tickethandoff',models.CheckConstraint(condition=~models.Q(source=models.F('target')),name='ticket_handoff_not_self')),
    ]
