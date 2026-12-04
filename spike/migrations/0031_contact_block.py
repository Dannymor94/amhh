from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0030_content_moderation')]
    operations=[
        migrations.CreateModel(name='ContactBlock',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('owner',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('target',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('contactblock',models.CheckConstraint(condition=~models.Q(owner=models.F('target')),name='contact_block_not_self')),
        migrations.AddConstraint('contactblock',models.UniqueConstraint(fields=('owner','target'),name='one_contact_block_pair')),
    ]
