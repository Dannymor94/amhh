from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, Client
from django.utils import timezone
from .models import Member, Listing, Profile, Skill, Application
from .search import discover
from .services import Rejected

class DiscoveryTests(TransactionTestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user(username='synthetic_search')
        self.actor=Member.objects.create(active=True,unit=1,user=self.user)
        self.owner=Member.objects.create(active=True,unit=2)
        self.inactive=Member.objects.create(active=False,unit=2)
        self.now=timezone.now()
    def listing(self,title,**kwargs):
        defaults={'owner':self.owner,'kind':'work','title':title,'expires_at':self.now+timedelta(days=1)}
        return Listing.objects.create(**(defaults|kwargs))
    def test_russian_morphology_synonyms_and_filters(self):
        expected=self.listing('Ищем разработчика')
        self.listing('Программист',status='archived')
        self.listing('Программист',owner=self.inactive)
        self.listing('Программист',expires_at=self.now-timedelta(seconds=1))
        self.listing('Программист',kind='learning')
        result=discover(self.actor.pk,'программист','work')
        self.assertEqual([x['id'] for x in result['listings']],[expected.pk])
    def test_opt_in_profile_and_skill(self):
        skill=Skill.objects.create(name='Python')
        profile=Profile.objects.create(member=self.owner,headline='Инженер',discoverable=True)
        profile.skills.add(skill)
        Profile.objects.create(member=self.inactive,headline='Python',discoverable=True)
        Profile.objects.create(member=self.actor,headline='Python',discoverable=False)
        self.assertEqual([x['id'] for x in discover(self.actor.pk,'Python','people')['profiles']],[profile.pk])
        with self.assertRaises(Rejected): discover(self.inactive.pk,'Python')
    def test_mobile_html_authenticated_apply_and_escape(self):
        item=self.listing('<script>synthetic</script>',description='Python')
        c=Client(enforce_csrf_checks=True)
        self.assertEqual(c.get('/').status_code,404)
        c.force_login(self.user)
        response=c.get('/',{'q':'Python'})
        self.assertContains(response,'&lt;script&gt;synthetic&lt;/script&gt;')
        self.assertNotContains(response,'<script>synthetic</script>')
        self.assertContains(response,'width=device-width')
        self.assertIn('no-store',response['Cache-Control'])
        url=f'/listings/{item.pk}/'
        self.assertEqual(c.get(url).status_code,200)
        self.assertEqual(c.post(url+'apply/').status_code,403)
        token=c.cookies['csrftoken'].value
        for _ in range(2):
            self.assertEqual(c.post(url+'apply/',HTTP_X_CSRFTOKEN=token).status_code,302)
        self.assertEqual(Application.objects.count(),1)
        self.assertContains(c.get(url),'Отклик отправлен')
        self.owner.active=False
        self.owner.save()
        self.assertEqual(c.get(url).status_code,404)
        self.assertEqual(c.post(url+'apply/',HTTP_X_CSRFTOKEN=token).status_code,404)
    def test_invalid_queries(self):
        with self.assertRaises(ValueError): discover(self.actor.pk,'x'*121)
        with self.assertRaises(ValueError): discover(self.actor.pk,'','unknown')
