from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0009_listing_reminder')]
    operations=[
        migrations.AddField(model_name='supportticket',name='conflict_member',field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        migrations.CreateModel(name='AgreementDispute',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('revision',models.PositiveIntegerField()),('status',models.CharField(default='open',max_length=16)),
            ('resolution',models.CharField(blank=True,default='',max_length=16)),('reason',models.TextField(blank=True,default='')),
            ('resolved_at',models.DateTimeField(blank=True,null=True)),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('ticket',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='dispute',to='spike.supportticket')),
            ('resolver',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ],options={'constraints':[models.UniqueConstraint(fields=('agreement',),condition=models.Q(status='open'),name='one_open_dispute')]}),
    ]
