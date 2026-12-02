from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0010_disputes')]
    operations=[migrations.CreateModel(name='InitiativeDecision',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('reason',models.TextField()),
        ('votes_snapshot',models.PositiveIntegerField()),
        ('created_at',models.DateTimeField(auto_now_add=True)),
        ('initiative',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='decision',to='spike.initiative')),
        ('reviewer',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
    ])]
