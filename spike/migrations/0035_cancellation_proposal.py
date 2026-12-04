from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0034_structured_market')]
    operations=[
        migrations.CreateModel(name='CancellationProposal',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('revision',models.PositiveIntegerField()),('reason',models.TextField()),
            ('status',models.CharField(max_length=16,default='pending')),
            ('created_at',models.DateTimeField(auto_now_add=True)),('decided_at',models.DateTimeField(null=True,blank=True)),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('proposed_by',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ]),
        migrations.AddConstraint('cancellationproposal',models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','declined','withdrawn','superseded']),name='valid_cancellation_status')),
        migrations.AddConstraint('cancellationproposal',models.UniqueConstraint(fields=('agreement',),condition=models.Q(status='pending'),name='one_pending_cancellation')),
        migrations.AddConstraint('cancellationproposal',models.UniqueConstraint(fields=('agreement','revision'),name='one_cancellation_revision')),
    ]
