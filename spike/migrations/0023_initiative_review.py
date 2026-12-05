from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0022_finance_report')]
    operations=[
        migrations.CreateModel(name='InitiativeReviewGrant',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('expires_at',models.DateTimeField()),
            ('revoked_at',models.DateTimeField(blank=True,null=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('initiative',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.initiative')),
            ('grantor',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
            ('reviewer',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to='spike.member')),
        ]),
        migrations.AddConstraint('initiativereviewgrant',models.UniqueConstraint(fields=('initiative',),condition=models.Q(revoked_at__isnull=True),name='one_current_initiative_review_grant')),
        migrations.AddConstraint('initiativereviewgrant',models.CheckConstraint(condition=~models.Q(grantor=models.F('reviewer')),name='initiative_grant_not_self')),
        migrations.CreateModel(name='InitiativeAcceptance',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('decision',models.CharField(max_length=20)),
            ('reason',models.TextField()),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('initiative',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.initiative')),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('reviewer',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('grant',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='spike.initiativereviewgrant')),
        ]),
        migrations.AddConstraint('initiativeacceptance',models.CheckConstraint(condition=models.Q(decision__in=['accepted','changes_requested']),name='valid_initiative_acceptance')),
    ]
