from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0021_admin_action')]
    operations=[
        migrations.CreateModel(name='FinanceReport',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('period',models.DateField()),
            ('revision',models.PositiveIntegerField()),
            ('opening_kopecks',models.PositiveBigIntegerField()),
            ('donations_kopecks',models.PositiveBigIntegerField()),
            ('expenses_kopecks',models.PositiveBigIntegerField()),
            ('monthly_cost_kopecks',models.PositiveBigIntegerField()),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('publisher',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ]),
        migrations.AddConstraint('financereport',models.UniqueConstraint(fields=('period','revision'),name='one_finance_report_revision')),
        migrations.AddConstraint('financereport',models.CheckConstraint(condition=models.Q(revision__gte=1),name='finance_positive_revision')),
        migrations.AddConstraint('financereport',models.CheckConstraint(condition=models.Q(expenses_kopecks__lte=models.F('opening_kopecks')+models.F('donations_kopecks')),name='finance_nonnegative_closing')),
    ]
