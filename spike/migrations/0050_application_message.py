from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0049_candidate_invitation')]
    operations=[
        migrations.CreateModel(name='ApplicationMessage',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('nonce',models.UUIDField()),('body',models.TextField()),('created_at',models.DateTimeField(auto_now_add=True)),
            ('application',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.application')),
            ('sender',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ],options={'constraints':[models.UniqueConstraint(fields=('application','sender','nonce'),name='one_application_message_nonce')],
            'indexes':[models.Index(fields=('application','id'),name='app_message_thread_idx'),models.Index(fields=('sender','created_at'),name='app_message_sender_time')]}),
    ]
