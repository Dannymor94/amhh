"""CI-only upgrade from the pre-market schema; no real records."""
import os,re,sys
import django
django.setup()
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from datetime import timedelta

def guard():
    assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('CI')=='true'
    assert re.fullmatch(r'amhh_market_upgrade_[0-9]+_[0-9]+',connection.settings_dict['NAME'])
    assert connection.settings_dict['HOST'] in {'127.0.0.1','localhost'}

def seed():
    apps=MigrationExecutor(connection).loader.project_state([('spike','0011_initiative_decision')]).apps
    M=apps.get_model('spike','Member');L=apps.get_model('spike','Listing')
    A=apps.get_model('spike','Application');G=apps.get_model('spike','Agreement')
    R=apps.get_model('spike','TermsRevision')
    a=M.objects.create(active=True,unit=1);b=M.objects.create(active=True,unit=2)
    for kind in ('work','freelance','learning'):
        row=L.objects.create(owner=a,kind=kind,title=kind,description='Old initial',expires_at=timezone.now()+timedelta(days=1),capacity=2)
        app=A.objects.create(listing=row,member=b,accepted=True)
        g=G.objects.create(application=app,terms='Old initial')
        if kind=='learning':
            R.objects.create(agreement=g,revision=2,proposed_by=a,text='Old revised',status='accepted')
            g.terms='Old revised';g.revision=2;g.save()
    print('MARKET_LEGACY_SEED_PASS')

def verify():
    from .models import Listing,Application,Agreement
    from .services import confirm
    expected={'work':('hire','employer','jobseeker'),'freelance':('seek_service','client','provider'),'learning':('teach','teacher','learner')}
    assert Listing.objects.count()==3
    for g in Agreement.objects.select_related('application__listing'):
        l=g.application.listing
        assert (l.intent,g.owner_role,g.applicant_role)==expected[l.kind]
        assert g.application.status=='accepted'
        if l.kind=='learning':
            assert g.initial_terms is None and g.terms=='Old revised'
        else:
            assert g.initial_terms=='Old initial'
        from .market_contract import EVIDENCE
        confirm(g.pk,l.owner_id,g.revision,EVIDENCE[g.owner_role])
        assert confirm(g.pk,g.application.member_id,g.revision,EVIDENCE[g.applicant_role]).status=='completed'
    print('MARKET_UPGRADE_PASS intents=3 legacy_agreements=3 unknown_original_preserved=1')

if __name__=='__main__':
    guard()
    {'seed':seed,'verify':verify}[sys.argv[1]]()
