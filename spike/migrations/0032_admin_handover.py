from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0031_contact_block')]
    operations=[
        migrations.CreateModel(name='AdminHandover',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('status',models.CharField(max_length=16,default='pending')),
            ('created_at',models.DateTimeField(auto_now_add=True)),('expires_at',models.DateTimeField()),
            ('decided_at',models.DateTimeField(blank=True,null=True)),
            ('source',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('target',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('adminhandover',models.CheckConstraint(condition=~models.Q(source=models.F('target')),name='handover_not_self')),
        migrations.AddConstraint('adminhandover',models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','cancelled','declined','expired']),name='handover_valid_state')),
        migrations.AddConstraint('adminhandover',models.UniqueConstraint(fields=('source',),condition=models.Q(status='pending'),name='one_pending_admin_handover')),
    ]
