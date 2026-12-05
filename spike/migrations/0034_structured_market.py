from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0033_saved_market')]
    operations=[
        *[migrations.AddField(model,name,field) for model in ('listing','savedsearch') for name,field in (
            ('region',models.CharField(max_length=120,blank=True,default='')),
            ('pay_mode',models.CharField(max_length=16,default='unspecified')),
            ('pay_unit',models.CharField(max_length=16,default='unspecified')),
            ('pay_min',models.PositiveIntegerField(default=0)),
            ('pay_max',models.PositiveIntegerField(default=0)),
        )],
        migrations.AddConstraint('listing',models.CheckConstraint(condition=models.Q(pay_mode__in=['unspecified','negotiable','free'],pay_unit='unspecified',pay_min=0,pay_max=0)|models.Q(pay_mode='range',pay_unit__in=['hour','month','project','session','course'],pay_min__gte=1,pay_max__gte=models.F('pay_min'),pay_max__lte=100000000),name='valid_listing_pay')),
        migrations.RemoveConstraint('savedsearch','one_saved_search'),
        migrations.AddConstraint('savedsearch',models.UniqueConstraint(fields=('member','query','kind','side','format','region','pay_mode','pay_unit','pay_min','pay_max'),name='one_saved_search')),
    ]
