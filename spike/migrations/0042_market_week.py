from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0041_planned_support_absence')]
    operations=[migrations.CreateModel(name='MarketWeek',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('week',models.DateField(unique=True)),('observed_at',models.DateTimeField()),
        ('rows',models.JSONField(default=list)),('suppressed',models.BooleanField(default=False)),
    ])]
