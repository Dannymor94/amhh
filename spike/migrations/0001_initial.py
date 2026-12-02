from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name='Member',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('user', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ('active', models.BooleanField(default=False)),
            ('unit', models.PositiveIntegerField()),
            ('role', models.CharField(default='member', max_length=32)),
            ],
        ),
        migrations.CreateModel(
            name='Listing',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.member')),
            ('kind', models.CharField(default='freelance', max_length=16)),
            ('status', models.CharField(default='active', max_length=16)),
            ('capacity', models.PositiveIntegerField(default=1)),
            ('revision', models.PositiveIntegerField(default=0)),
            ('expires_at', models.DateTimeField()),
            ],
            options={'constraints': [models.CheckConstraint(condition=models.Q(capacity__gte=1), name='positive_capacity')]},
        ),
        migrations.CreateModel(
            name='Application',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('listing', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.listing')),
            ('member', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.member')),
            ('accepted', models.BooleanField(default=False)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('listing','member'), name='one_application_per_member')]},
        ),
        migrations.CreateModel(
            name='Agreement',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('application', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, to='spike.application')),
            ('status', models.CharField(default='active', max_length=16)),
            ('revision', models.PositiveIntegerField(default=1)),
            ],
        ),
        migrations.CreateModel(
            name='Confirmation',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('agreement', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.agreement')),
            ('member', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.member')),
            ('revision', models.PositiveIntegerField()),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('agreement','member','revision'), name='one_confirmation_per_revision')]},
        ),
        migrations.CreateModel(
            name='OutboxEvent',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('key', models.CharField(max_length=120, unique=True)),
            ('kind', models.CharField(max_length=40)),
            ('payload', models.JSONField(default=dict)),
            ('status', models.CharField(default='pending', max_length=16)),
            ('token', models.PositiveBigIntegerField(default=0)),
            ('lease_until', models.DateTimeField(null=True)),
            ('attempts', models.PositiveIntegerField(default=0)),
            ('available_at', models.DateTimeField(null=True)),
            ('error_code', models.CharField(blank=True, default='', max_length=32)),
            ],
        ),
        migrations.CreateModel(
            name='EventReceipt',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('event', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, to='spike.outboxevent')),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name='RecoveryAction',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('event', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.outboxevent')),
            ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='spike.member')),
            ('prior_token', models.PositiveBigIntegerField()),
            ('prior_attempts', models.PositiveIntegerField()),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('event','prior_token'), name='one_retry_per_failed_claim')]},
        ),
        migrations.CreateModel(
            name='WorkerHeartbeat',
            fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('name', models.CharField(max_length=32, unique=True)),
            ('last_tick', models.DateTimeField()),
            ],
        ),
    ]
