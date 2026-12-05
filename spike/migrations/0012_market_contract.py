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
    ]
