from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('spike', '0015_market_hardening')]
    operations = [migrations.AddField('profile', 'revision', models.PositiveBigIntegerField(default=1))]
