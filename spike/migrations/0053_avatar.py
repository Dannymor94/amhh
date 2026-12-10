from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0052_resume_draft')]
    operations=[migrations.CreateModel(name='Avatar',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('kind',models.CharField(max_length=8)),
        ('png',models.BinaryField(max_length=45000)),
        ('version',models.UUIDField(editable=False)),
        ('updated_at',models.DateTimeField(auto_now=True)),
        ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
    ],options={'constraints':[
        models.UniqueConstraint(fields=('member','kind'),name='one_avatar_per_kind'),
        models.CheckConstraint(condition=models.Q(kind__in=['person','company']),name='valid_avatar_kind'),
    ]})]
