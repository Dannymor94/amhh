from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0029_profile_contact')]
    operations=[
        migrations.AddField('listing','moderation_hidden',models.BooleanField(default=False)),
        migrations.AddField('profile','moderation_hidden',models.BooleanField(default=False)),
        migrations.CreateModel(name='ContentReport',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('decision',models.CharField(max_length=16,blank=True,default='')),
            ('reason',models.TextField(blank=True,default='')),
            ('decided_at',models.DateTimeField(blank=True,null=True)),
            ('restored_at',models.DateTimeField(blank=True,null=True)),
            ('restore_reason',models.TextField(blank=True,default='')),
            ('ticket',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.supportticket')),
            ('listing',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='spike.listing')),
            ('profile',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='spike.profile')),
        ]),
        migrations.AddConstraint('contentreport',models.CheckConstraint(condition=models.Q(listing__isnull=False,profile__isnull=True)|models.Q(listing__isnull=True,profile__isnull=False),name='content_report_one_target')),
        migrations.AddConstraint('contentreport',models.CheckConstraint(condition=models.Q(decision__in=['','hide','keep']),name='content_report_valid_decision')),
    ]
