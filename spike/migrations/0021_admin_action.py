from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0020_privacy_request')]
    operations=[migrations.CreateModel(name='AdminAction',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('action',models.CharField(max_length=32)),
        ('object_id',models.PositiveBigIntegerField()),
        ('details',models.JSONField(default=dict)),
        ('created_at',models.DateTimeField(auto_now_add=True)),
        ('actor',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
    ])]
