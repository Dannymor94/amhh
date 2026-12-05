from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0013_market_automation')]
    operations=[migrations.CreateModel(name='MarketSnapshot',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('as_of',models.DateField()),
        ('markets',models.JSONField(default=list)),
        ('profiles',models.JSONField(default=list)),
    ])]
