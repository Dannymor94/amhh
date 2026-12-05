from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0042_market_week')]
    operations=[
        migrations.CreateModel(name='BudgetPlan',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('period',models.DateField()),('revision',models.PositiveIntegerField()),
            ('status',models.CharField(max_length=16,default='pending')),
            *[(name,models.PositiveBigIntegerField(default=0)) for name in ('infrastructure','support','development','other','expected_donations')],
            ('reason',models.CharField(blank=True,default='',max_length=1000)),
            ('created_at',models.DateTimeField(auto_now_add=True)),('decided_at',models.DateTimeField(blank=True,null=True)),
            ('author',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('reviewer',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('budgetplan',models.UniqueConstraint(fields=('period','revision'),name='one_budget_revision')),
        migrations.AddConstraint('budgetplan',models.UniqueConstraint(fields=('period',),condition=models.Q(status='pending'),name='one_pending_budget')),
        migrations.AddConstraint('budgetplan',models.CheckConstraint(condition=models.Q(revision__gte=1),name='positive_budget_revision')),
        migrations.AddConstraint('budgetplan',models.CheckConstraint(condition=models.Q(status__in=['pending','approved','rejected','withdrawn']),name='valid_budget_status')),
        migrations.AddConstraint('budgetplan',models.CheckConstraint(condition=models.Q(reviewer__isnull=True)|~models.Q(author=models.F('reviewer')),name='independent_budget_reviewer')),
    ]
