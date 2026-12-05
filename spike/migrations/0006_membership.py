from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0005_community')]
    operations=[
        migrations.CreateModel(name='Invitation',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('unit',models.PositiveIntegerField()),('digest',models.CharField(max_length=64,unique=True)),
            ('expires_at',models.DateTimeField()),
            ('issuer',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('used_by',models.OneToOneField(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.CreateModel(name='MembershipDecision',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('approved',models.BooleanField()),('created_at',models.DateTimeField(auto_now_add=True)),
            ('member',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('reviewer',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
    ]
