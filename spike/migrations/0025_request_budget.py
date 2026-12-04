from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0024_ticket_appeal')]
    operations=[migrations.CreateModel(name='RequestBudgetBucket',fields=[
        ('bucket',models.PositiveIntegerField(primary_key=True,serialize=False)),
        ('window_started',models.DateTimeField()),
        ('used',models.PositiveSmallIntegerField(default=0)),
    ])]
