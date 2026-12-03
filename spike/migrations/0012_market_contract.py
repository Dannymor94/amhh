from django.db import migrations,models

def backfill(apps,schema_editor):
    L=apps.get_model('spike','Listing')
    A=apps.get_model('spike','Application')
    G=apps.get_model('spike','Agreement')
    R=apps.get_model('spike','TermsRevision')
    legacy={'work':('hire','employer','jobseeker'),'freelance':('seek_service','client','provider'),'learning':('teach','teacher','learner')}
    if L.objects.exclude(kind__in=legacy).exists():
        raise RuntimeError('unclassified legacy listings; review before migration')
    for kind,(intent,owner,applicant) in legacy.items():
        L.objects.filter(kind=kind).update(intent=intent)
        G.objects.filter(application__listing__kind=kind).update(owner_role=owner,applicant_role=applicant)
    A.objects.filter(accepted=True).update(status='accepted')
    # Original terms cannot be reconstructed if an accepted amendment already exists.
    G.objects.exclude(pk__in=R.objects.filter(status='accepted').values('agreement_id')).update(initial_terms=models.F('terms'))

class Migration(migrations.Migration):
    dependencies=[('spike','0011_initiative_decision')]
    operations=[
        migrations.AddField('listing','intent',models.CharField(max_length=24,default='')),
        migrations.AddField('listing','format',models.CharField(max_length=16,default='unspecified')),
        migrations.AddField('listing','price_text',models.CharField(max_length=120,blank=True,default='')),
        migrations.AddField('listing','duration_text',models.CharField(max_length=120,blank=True,default='')),
        migrations.AddField('application','status',models.CharField(max_length=16,default='pending')),
        migrations.AddField('application','body',models.TextField(blank=True,default='')),
        migrations.AddField('agreement','owner_role',models.CharField(max_length=16,default=''),preserve_default=False),
        migrations.AddField('agreement','applicant_role',models.CharField(max_length=16,default=''),preserve_default=False),
        migrations.AddField('agreement','initial_terms',models.TextField(null=True,blank=True)),
        migrations.RunPython(backfill),
        migrations.AddConstraint('listing',models.CheckConstraint(condition=models.Q(kind='work',intent__in=['seek_job','hire'])|models.Q(kind='freelance',intent__in=['seek_service','offer_service'])|models.Q(kind='learning',intent__in=['seek_learning','teach']),name='valid_market_intent')),
        migrations.AddConstraint('application',models.CheckConstraint(condition=models.Q(accepted=True,status='accepted')|models.Q(accepted=False,status__in=['pending','rejected','withdrawn']),name='consistent_application_state')),
        migrations.AddConstraint('agreement',models.CheckConstraint(condition=models.Q(owner_role='employer',applicant_role='jobseeker')|models.Q(owner_role='jobseeker',applicant_role='employer')|models.Q(owner_role='client',applicant_role='provider')|models.Q(owner_role='provider',applicant_role='client')|models.Q(owner_role='teacher',applicant_role='learner')|models.Q(owner_role='learner',applicant_role='teacher'),name='valid_agreement_roles')),
    ]
