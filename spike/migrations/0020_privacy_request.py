from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0019_recovery_code')]
    operations=[
        migrations.CreateModel(name='PrivacyRequest',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('status',models.CharField(max_length=16,default='requested')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('acknowledged_by',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('acknowledged_at',models.DateTimeField(blank=True,null=True)),
        ]),
        migrations.AddConstraint('privacyrequest',models.CheckConstraint(condition=models.Q(status__in=['requested','acknowledged','cancelled']),name='valid_privacy_request_status')),
        migrations.AddConstraint('privacyrequest',models.UniqueConstraint(fields=('member',),condition=models.Q(status__in=['requested','acknowledged']),name='one_open_privacy_request')),
    ]
