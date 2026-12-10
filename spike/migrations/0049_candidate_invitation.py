from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0048_employer_card')]
    operations=[
        migrations.AddField('application','hiring_stage',models.CharField(max_length=16,default='new')),
        migrations.AddConstraint('application',models.CheckConstraint(condition=models.Q(hiring_stage__in=['new','screening','interview']),name='valid_hiring_stage')),
        migrations.CreateModel(name='CandidateInvitation',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('listing_content_revision',models.PositiveBigIntegerField()),
            ('status',models.CharField(max_length=16,default='pending')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('candidate',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('listing',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.listing')),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('listing','candidate'),name='one_candidate_invite_per_listing'),
            models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','declined','withdrawn']),name='valid_candidate_invite_state'),
        ]}),
    ]
