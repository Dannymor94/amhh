"""Sequential synthetic scale sample; not concurrency or host qualification."""
from datetime import timedelta
from time import perf_counter
from django.db import connection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .models import Member,Listing,Application,Profile,Skill,MarketSnapshot,MarketWeek
from .search import discover
from .guide import guide
from .worker import run_tick,health

class CandidateScaleTests(TransactionTestCase):
    def test_bounded_output_and_measure_sequential_market_queries(self):
        now=timezone.now()
        members=Member.objects.bulk_create([Member(active=True,unit=1+i%20) for i in range(300)])
        skills=Skill.objects.bulk_create([Skill(name=f'synthetic-skill-{i}') for i in range(6)])
        pairs=[('work','seek_job'),('work','hire'),('freelance','seek_service'),('freelance','offer_service'),('learning','seek_learning'),('learning','teach')]
        listings=Listing.objects.bulk_create([
            Listing(owner_id=members[i%300].pk,kind=pairs[i%6][0],intent=pairs[i%6][1],
                format='course' if i%6>=4 else 'remote',title='Синтетический специалист',
                description='Практическое сотрудничество',expires_at=now+timedelta(days=30),capacity=3)
            for i in range(3000)],batch_size=500)
        Listing.skills.through.objects.bulk_create([Listing.skills.through(listing_id=row.pk,skill_id=skills[(i//6)%6].pk) for i,row in enumerate(listings)],batch_size=500)
        Application.objects.bulk_create([Application(listing_id=row.pk,member_id=members[(i+j)%300].pk) for i,row in enumerate(listings) for j in (1,2)],batch_size=500)
        profiles=Profile.objects.bulk_create([Profile(member_id=m.pk,headline='Синтетический специалист',discoverable=True,open_until=now+timedelta(days=30)) for m in members])
        Profile.skills.through.objects.bulk_create([Profile.skills.through(profile_id=p.pk,skill_id=skills[i%6].pk) for i,p in enumerate(profiles)],batch_size=500)
        times={}
        def sample(name,operation):
            started=perf_counter()
            with CaptureQueriesContext(connection) as queries:
                result=operation()
            times[name]=(round((perf_counter()-started)*1000,1),len(queries))
            return result
        data=sample('search',lambda:discover(members[0].pk,q='специалист',kind='work'))
        self.assertEqual(len(data['listings']),30)
        self.assertTrue(all(row['kind']=='work' for row in data['listings']))
        hints=sample('guide',lambda:guide(members[0].pk))
        self.assertLessEqual(len(hints['actions']),6)
        self.assertTrue(hints['has_publication'])
        sample('first_tick',lambda:run_tick(clock=lambda:now,limit=5))
        self.assertEqual(health(now)['analytics_errors'],0)
        self.assertTrue(MarketSnapshot.objects.exists())
        self.assertTrue(MarketWeek.objects.exists())
        sample('warm_tick',lambda:run_tick(clock=lambda:now,limit=5))
        self.assertEqual(MarketWeek.objects.count(),1)
        self.assertLessEqual(len(MarketSnapshot.objects.get().markets),100)
        self.assertLessEqual(times['search'][1],20)
        self.assertLessEqual(times['guide'][1],30)
        print('SCALE_SAMPLE_PASS members=300 listings=3000 applications=6000 profiles=300 '+ ' '.join(f'{key}_ms={ms} {key}_queries={n}' for key,(ms,n) in times.items()),flush=True)
