from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0004_opportunities')]
    operations=[
        migrations.CreateModel(name='Initiative', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('author',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT)),
            ('title',models.CharField(max_length=120)),
            ('description',models.TextField()),
            ('status',models.CharField(max_length=16, default='open')),
            ('listing',models.OneToOneField(to='spike.listing', on_delete=django.db.models.deletion.PROTECT, null=True, blank=True)),
        ]),
        migrations.CreateModel(name='InitiativeVote', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('initiative',models.ForeignKey(to='spike.initiative', on_delete=django.db.models.deletion.PROTECT)),
            ('member',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT)),
        ],options={'constraints':[models.UniqueConstraint(fields=('initiative','member'), name='one_initiative_vote')]}),
        migrations.CreateModel(name='LearningGroup', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('organizer',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT)),
            ('title',models.CharField(max_length=120)),
            ('description',models.TextField()),
            ('status',models.CharField(max_length=16, default='forming')),
        ]),
        migrations.CreateModel(name='GroupInterest', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('group',models.ForeignKey(to='spike.learninggroup', on_delete=django.db.models.deletion.PROTECT)),
            ('member',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT)),
        ],options={'constraints':[models.UniqueConstraint(fields=('group','member'), name='one_group_interest')]}),
        migrations.CreateModel(name='Gratitude', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('agreement',models.ForeignKey(to='spike.agreement', on_delete=django.db.models.deletion.PROTECT)),
            ('member',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[models.UniqueConstraint(fields=('agreement','member'), name='one_gratitude')]}),
        migrations.CreateModel(name='SupportTicket', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('author',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT)),
            ('assignee',models.ForeignKey(to='spike.member', on_delete=django.db.models.deletion.PROTECT, null=True, blank=True, related_name='+')),
            ('category',models.CharField(max_length=20)),
            ('body',models.TextField()),
            ('status',models.CharField(max_length=16, default='open')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ]),
    ]
