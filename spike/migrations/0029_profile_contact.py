from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0028_listing_content_revision')]
    operations=[
        migrations.AddField('profile','experience',models.TextField(blank=True,default='')),
        migrations.AddField('profile','interests',models.TextField(blank=True,default='')),
        migrations.AddField('profile','region',models.CharField(max_length=120,blank=True,default='')),
        migrations.AddField('profile','contact_opt_in',models.BooleanField(default=False)),
        migrations.CreateModel(name='ContactRequest',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('body',models.TextField()),('reply',models.TextField(blank=True,default='')),
            ('status',models.CharField(max_length=16,default='pending')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('sender',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('recipient',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('contactrequest',models.CheckConstraint(condition=~models.Q(sender=models.F('recipient')),name='contact_not_self')),
        migrations.AddConstraint('contactrequest',models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','declined','withdrawn']),name='contact_valid_state')),
        migrations.AddConstraint('contactrequest',models.UniqueConstraint(fields=('sender','recipient'),name='one_contact_per_direction')),
    ]
