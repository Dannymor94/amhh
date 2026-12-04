from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Skill,Profile,Listing
from .search import discover
from .opportunity_map import skill_map,refresh_market_snapshot

class MapTests(TransactionTestCase):
    def setUp(self):
        self.actor=Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_map'))
        self.skill=Skill.objects.create(name='python')
        self.rare=Skill.objects.create(name='rare-synthetic')
    def test_open_status_requires_consent_and_expires(self):
        self.client.force_login(self.actor.user)
        self.client.post('/me/profile/',{'revision':0,'headline':'Engineer','skills':'python','open_to_opportunities':'on'})
        self.assertFalse(Profile.objects.exists())
        self.assertEqual(self.client.post('/me/profile/',{'revision':0,'headline':'Engineer','skills':'python','discoverable':'on','open_to_opportunities':'on'}).status_code,302)
        p=Profile.objects.get()
        self.assertTrue(p.open_until>timezone.now())
        self.assertEqual(len(discover(self.actor.pk,'','open')['profiles']),1)
        p.open_until=timezone.now()-timedelta(seconds=1)
        p.save()
        self.assertEqual(discover(self.actor.pk,'','open')['profiles'],[])
        self.assertEqual(len(discover(self.actor.pk,'','people')['profiles']),1)
    def test_map_counts_and_small_cells(self):
        for i in range(5):
            person=Member.objects.create(active=True,unit=2)
            profile=Profile.objects.create(member=person,headline='Synthetic',discoverable=True,open_until=timezone.now()+timedelta(days=3))
            profile.skills.add(self.skill)
            listing=Listing.objects.create(owner=person,title='Synthetic',expires_at=timezone.now()+timedelta(days=3))
            listing.skills.add(self.skill)
            if i==0: listing.skills.add(self.rare)
        now=timezone.now()
        self.assertTrue(refresh_market_snapshot(now))
        data=skill_map(self.actor.pk)
        self.assertEqual(data['rows'][0]['demand']['participants'],'5–9')
        self.assertIsNone(data['rows'][0]['offer'])
        self.assertEqual(data['profiles'],[{'name':'python','participants':'5–9'}])
        Profile.objects.filter(member=person).update(discoverable=False)
        self.assertFalse(refresh_market_snapshot(now))
        self.assertEqual(skill_map(self.actor.pk),data)
        self.assertTrue(refresh_market_snapshot(now+timedelta(days=1)))
        self.assertEqual(skill_map(self.actor.pk)['profiles'],[])
        self.assertEqual(self.client.get('/map/').status_code,404)
        self.client.force_login(self.actor.user)
        self.assertNotContains(self.client.get('/map/'),'rare-synthetic')

    def test_group_discovery_counts_distinct_people_and_separates_formats(self):
        now=timezone.now()
        owner=Member.objects.create(active=True,unit=2)
        def add(person,fmt):
            row=Listing.objects.create(owner=person,kind='learning',intent='seek_learning',format=fmt,
                expires_at=now+timedelta(days=3))
            row.skills.add(self.skill)
        for _ in range(6):add(owner,'mentoring')
        for _ in range(5):add(Member.objects.create(active=True,unit=2),'course')
        refresh_market_snapshot(now)
        rows=skill_map(self.actor.pk)['rows']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['format'],'Курсы')
        self.assertTrue(rows[0]['group_candidate'])
        self.assertIsNone(rows[0]['offer'])
        self.assertEqual(rows[0]['demand']['participants'],'5–9')
