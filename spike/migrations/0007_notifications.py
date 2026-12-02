from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0006_membership')]
    operations=[migrations.CreateModel(name='Notification',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('key',models.CharField(max_length=160)),
        ('kind',models.CharField(max_length=32)),
        ('object_id',models.PositiveBigIntegerField()),
        ('created_at',models.DateTimeField(auto_now_add=True)),
        ('read_at',models.DateTimeField(blank=True,null=True)),
        ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
    ],options={'constraints':[models.UniqueConstraint(fields=('member','key'),name='one_notification_key')]})]
