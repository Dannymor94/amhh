from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0035_cancellation_proposal')]
    operations=[
        migrations.CreateModel(name='AgreementMilestone',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('title',models.CharField(max_length=160)),('due_date',models.DateField(blank=True,null=True)),
            ('status',models.CharField(max_length=16,default='proposed')),('revision',models.PositiveIntegerField(default=1)),
            ('created_at',models.DateTimeField(auto_now_add=True)),('updated_at',models.DateTimeField(auto_now=True)),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('proposed_by',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('responsible',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('agreementmilestone',models.CheckConstraint(condition=models.Q(status__in=['proposed','planned','submitted','done','declined','withdrawn']),name='valid_milestone_status')),
        migrations.AddConstraint('agreementmilestone',models.CheckConstraint(condition=models.Q(revision__gte=1),name='positive_milestone_revision')),
    ]
