from django.db import migrations,models
import django.db.models.deletion
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[('spike','0012_market_constraints')]
    operations=[
        migrations.AddField('profile','recommendations_opt_in',models.BooleanField(default=False)),
        migrations.CreateModel(name='MarketSubscription',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('intent',models.CharField(max_length=24)),
            ('format',models.CharField(max_length=16,default='unspecified')),
            ('next_scan_at',models.DateTimeField(default=django.utils.timezone.now,db_index=True)),
            ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('skill',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.skill')),
        ],options={'constraints':[models.UniqueConstraint(fields=('member','skill','intent','format'),name='one_market_subscription')]}),
        migrations.CreateModel(name='RecurringNeed',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('interval_days',models.PositiveSmallIntegerField(default=0)),
            ('revision',models.PositiveIntegerField(default=1)),
            ('next_due',models.DateTimeField(null=True,blank=True,db_index=True)),
            ('listing',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='recurrence',to='spike.listing')),
        ],options={'constraints':[models.CheckConstraint(condition=models.Q(interval_days=0,next_due__isnull=True)|models.Q(interval_days__in=[7,30,90],next_due__isnull=False),name='valid_recurrence_schedule')]}),
    ]
