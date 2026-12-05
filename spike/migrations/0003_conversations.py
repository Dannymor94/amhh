from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0002_domains')]
    operations=[
        migrations.CreateModel(name='Message',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('nonce',models.UUIDField()),('body',models.TextField()),('created_at',models.DateTimeField(auto_now_add=True)),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('sender',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ],options={'constraints':[models.UniqueConstraint(fields=('agreement','sender','nonce'),name='one_message_per_nonce')]}),
        migrations.CreateModel(name='Review',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('score',models.PositiveSmallIntegerField()),('body',models.TextField(blank=True,default='')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('author',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('agreement','author'),name='one_review_per_author'),
            models.CheckConstraint(condition=models.Q(score__gte=1,score__lte=5),name='review_score_range'),
        ]}),
    ]
