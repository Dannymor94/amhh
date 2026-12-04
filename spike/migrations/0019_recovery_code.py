from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0018_market_snapshot_suppression')]
    operations=[migrations.CreateModel(name='RecoveryCode',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('digest',models.CharField(max_length=64)),
        ('created_at',models.DateTimeField(auto_now_add=True)),
        ('member',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,to='spike.member')),
    ])]
