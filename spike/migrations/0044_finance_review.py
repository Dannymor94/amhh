from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0043_budget_plan')]
    operations=[
        migrations.CreateModel(name='FinanceReview',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('decision',models.CharField(max_length=16)),('reason',models.CharField(max_length=1000)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('report',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.financereport')),
            ('reviewer',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ]),
        migrations.AddConstraint('financereview',models.CheckConstraint(condition=models.Q(decision__in=['checked','discrepancy']),name='valid_finance_review')),
    ]
