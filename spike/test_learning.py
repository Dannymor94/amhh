from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,GroupInterest,Notification,AutomationRules
from .learning import create,change
from .community import interest,start_group,leave_group
from .services import Rejected

class LearningTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.owner,self.a,self.b,self.c,self.d=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_group_'+n)) for n in ('owner','a','b','c','d')]
        AutomationRules.objects.create(pk=1,group_min=2)
        today=timezone.localdate()
        self.g=create(self.owner.pk,'Synthetic course','Program',2,today,today,'18:00 UTC','Python')
    def act(self,person,action,participant=None):
        self.g.refresh_from_db()
        return change(person.pk,self.g.pk,self.g.revision,action,participant)
    def state(self,person): return GroupInterest.objects.get(group=self.g,member=person).state
    def test_fifo_capacity_and_privacy(self):
        for person in (self.a,self.b,self.c,self.d): self.act(person,'join')
        self.assertEqual([self.state(x) for x in (self.a,self.b,self.c,self.d)],['enrolled','enrolled','waitlisted','waitlisted'])
        with self.assertRaises(Rejected): interest(self.a.pk,self.g.pk)
        with self.assertRaises(Rejected): leave_group(self.a.pk,self.g.pk)
        with self.assertRaises(Rejected): start_group(self.owner.pk,self.g.pk)
        self.act(self.a,'leave')
        self.assertEqual(self.state(self.c),'enrolled')
        self.assertEqual(self.state(self.d),'waitlisted')
        self.assertEqual(Notification.objects.filter(member=self.c,kind='group_promoted').count(),1)
        self.act(self.a,'join')
        self.assertEqual(self.state(self.a),'waitlisted')
        self.act(self.b,'leave')
        self.assertEqual(self.state(self.d),'enrolled')
        from .models import Profile,ContactBlock
        visible=Profile.objects.create(member=self.c,headline='Synthetic learner',display_name='Visible learner',discoverable=True)
        Profile.objects.create(member=self.d,headline='Hidden learner',discoverable=False)
        url=f'/learning/groups/{self.g.pk}/'
        self.client.force_login(self.a.user)
        response=self.client.get(url)
        self.assertEqual(response.context['roster'],[])
        self.assertNotContains(response,'Visible learner')
        self.client.force_login(self.owner.user)
        response=self.client.get(url)
        self.assertContains(response,'Visible learner')
        self.assertNotContains(response,'Hidden learner')
        self.assertContains(response,'Участник · профиль недоступен')
        ContactBlock.objects.create(owner=self.c,target=self.owner)
        self.assertNotContains(self.client.get(url),'Visible learner')
        ContactBlock.objects.all().delete()
        visible.moderation_hidden=True;visible.save(update_fields=['moderation_hidden'])
        self.assertNotContains(self.client.get(url),'Visible learner')
    def test_start_attendance_and_stale_actions(self):
        self.act(self.a,'join');self.act(self.b,'join')
        with self.assertRaises(Rejected): self.act(self.a,'start')
        with self.assertRaises(Rejected): change(self.owner.pk,self.g.pk,1,'start')
        self.act(self.owner,'start')
        with self.assertRaises(Rejected): self.act(self.c,'join')
        self.act(self.owner,'finish')
        with self.assertRaises(Rejected): self.act(self.a,'offer_attendance',self.b.pk)
        self.act(self.owner,'offer_attendance',self.a.pk)
        self.assertEqual(self.state(self.a),'attendance_offered')
        with self.assertRaises(Rejected): self.act(self.b,'confirm_attendance')
        self.act(self.a,'confirm_attendance')
        self.assertEqual(self.state(self.a),'completed')
        with self.assertRaises(Rejected): self.act(self.a,'confirm_attendance')
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(f'/learning/groups/{self.g.pk}/'),'Участие подтверждено обеими сторонами')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner.user)
        self.assertEqual(csrf.post(f'/learning/groups/{self.g.pk}/action/',{'action':'finish','revision':self.g.revision}).status_code,403)
    def test_revoked_seat_released_explicitly(self):
        self.act(self.a,'join');self.act(self.b,'join');self.act(self.c,'join')
        self.a.active=False;self.a.save(update_fields=['active'])
        with self.assertRaises(Rejected): self.act(self.owner,'start')
        self.act(self.owner,'release_inactive',self.a.pk)
        self.assertEqual(self.state(self.c),'enrolled')
        self.act(self.owner,'start')


    def test_catalog_history_cancel_and_collective_demand_prefill(self):
        from .models import Listing,Skill
        from .opportunity_map import refresh_market_snapshot,suppress_snapshot
        self.act(self.a,'join')
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/learning/groups/?mode=mine'),'Synthetic course')
        self.act(self.owner,'cancel')
        self.assertNotContains(self.client.get('/learning/groups/'),'Synthetic course')
        self.assertNotContains(self.client.get('/community/'),'Synthetic course')
        self.assertContains(self.client.get('/learning/groups/?mode=mine'),'Synthetic course')
        self.assertEqual(Notification.objects.filter(member=self.a,kind='group_cancelled').count(),1)
        self.client.force_login(self.d.user)
        self.assertEqual(self.client.get(f'/learning/groups/{self.g.pk}/').status_code,404)
        skill=Skill.objects.create(name='synthetic-learning-topic')
        for person in (self.a,self.b,self.c,self.d,self.owner):
            listing=Listing.objects.create(owner=person,kind='learning',intent='seek_learning',format='course',expires_at=timezone.now()+timedelta(days=2))
            listing.skills.add(skill)
        refresh_market_snapshot(timezone.now())
        self.assertContains(self.client.get('/map/'),'synthetic-learning-topic')
        form=self.client.get('/learning/groups/new/?topic=synthetic-learning-topic')
        self.assertEqual(form.status_code,200)
        self.assertEqual(form.context['form'].initial['topic'],'synthetic-learning-topic')
        self.assertEqual(GroupInterest.objects.filter(group=self.g).count(),1)
        self.assertEqual(self.client.get('/learning/groups/new/?topic=unknown').status_code,404)
        suppress_snapshot(markets=True)
        self.assertEqual(self.client.get('/learning/groups/new/?topic=synthetic-learning-topic').status_code,404)

    def test_concurrent_last_seat_has_one_winner_and_fifo_retry(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections,connections
        self.act(self.a,'join')
        self.g.refresh_from_db()
        revision=self.g.revision
        group_id=self.g.pk
        gate=Barrier(2)
        def join(member_id):
            close_old_connections()
            try:
                gate.wait(timeout=10)
                try:
                    change(member_id,group_id,revision,'join')
                    return True
                except Rejected:
                    return False
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(join,[self.b.pk,self.c.pk]))
        self.assertEqual(outcomes.count(True),1)
        self.assertEqual(GroupInterest.objects.filter(group=self.g,state='enrolled').count(),2)
        loser=self.c if outcomes[0] else self.b
        self.act(loser,'join')
        self.assertEqual(self.state(loser),'waitlisted')
        self.assertEqual(GroupInterest.objects.filter(group=self.g,state='enrolled').count(),2)


    def test_existing_minimum_does_not_change_with_global_rules(self):
        self.act(self.a,'join');self.act(self.b,'join')
        AutomationRules.objects.filter(pk=1).update(group_min=5)
        self.act(self.owner,'start')
        self.g.refresh_from_db()
        self.assertEqual((self.g.status,self.g.minimum),('started',2))
        with self.assertRaises(Rejected):
            create(self.owner.pk,'New','Program',2,timezone.localdate(),timezone.localdate(),'18:00')

    def test_expired_forming_and_revoked_started_group_close_without_fake_result(self):
        from .learning import close_due
        from .models import LearningGroup
        now=timezone.now()
        self.act(self.a,'join')
        self.assertEqual(close_due(now+timedelta(days=1)),1)
        self.g.refresh_from_db()
        self.assertEqual((self.g.status,self.g.closure_reason),('cancelled','missed_start'))
        self.assertEqual(close_due(now+timedelta(days=1)),0)
        self.assertEqual(Notification.objects.filter(member=self.a,kind='group_auto_closed').count(),1)
        self.g=create(self.owner.pk,'Second','Program',2,timezone.localdate(),timezone.localdate(),'18:00')
        self.act(self.a,'join');self.act(self.b,'join');self.act(self.owner,'start')
        self.act(self.owner,'offer_attendance',self.a.pk)
        self.owner.active=False;self.owner.save(update_fields=['active'])
        self.assertEqual(close_due(now),1)
        self.g.refresh_from_db()
        self.assertEqual((self.g.status,self.g.closure_reason),('interrupted','organizer_unavailable'))
        self.assertEqual(self.state(self.b),'enrolled')
        self.assertEqual(self.state(self.a),'attendance_offered')
        self.act(self.a,'confirm_attendance')
        self.assertEqual(self.state(self.a),'completed')
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get(f'/learning/groups/{self.g.pk}/'),'закрыта без подтверждения завершения')
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.get(f'/learning/groups/{self.g.pk}/').status_code,404)

    def test_started_group_has_grace_then_interrupted(self):
        from .learning import close_due
        self.act(self.a,'join');self.act(self.b,'join');self.act(self.owner,'start')
        now=timezone.now()
        self.assertEqual(close_due(now+timedelta(days=7)),0)
        self.assertEqual(close_due(now+timedelta(days=8)),1)
        self.g.refresh_from_db()
        self.assertEqual((self.g.status,self.g.closure_reason),('interrupted','missing_finish'))
        self.assertEqual(self.state(self.a),'enrolled')


    def test_stale_http_requires_explicit_retry_and_respects_visibility(self):
        url=f'/learning/groups/{self.g.pk}/action/'
        self.act(self.a,'join')
        self.client.force_login(self.b.user)
        response=self.client.post(url,{'action':'join','revision':1})
        self.assertContains(response,'Состояние группы изменилось',status_code=409)
        self.assertIn('no-store',response['Cache-Control'])
        self.assertFalse(GroupInterest.objects.filter(group=self.g,member=self.b).exists())
        self.g.refresh_from_db()
        self.assertEqual(self.client.post(url,{'action':'join','revision':self.g.revision}).status_code,302)
        self.act(self.owner,'cancel')
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.post(url,{'action':'join','revision':1}).status_code,404)

    def test_progress_distinguishes_reserved_capacity_from_start_readiness(self):
        from django.urls import reverse
        self.act(self.a,'join');self.act(self.b,'join');self.act(self.c,'join')
        self.a.active=False;self.a.save(update_fields=['active'])
        AutomationRules.objects.filter(pk=1).update(group_min=5)
        self.client.force_login(self.owner.user)
        url=reverse('learning_detail',args=[self.g.pk])
        r=self.client.get(url)
        self.assertEqual((r.context['occupied'],r.context['enrolled'],r.context['waiting'],r.context['minimum'],r.context['needed']),(2,1,1,2,1))
        self.assertFalse(r.context['can_start'])
        self.assertContains(r,'aria-label="Занято мест" value="2" max="2"')
        self.assertContains(r,'aria-label="Минимум для старта" value="1" max="2"')
        self.assertNotContains(r,'value="start"')
        for path in ('/learning/groups/','/community/'):
            self.assertContains(self.client.get(path),'aria-label="Занято мест" value="2" max="2"')
        self.act(self.owner,'release_inactive',self.a.pk)
        r=self.client.get(url)
        self.assertTrue(r.context['can_start'])
        self.assertContains(r,'aria-label="Минимум для старта" value="2" max="2"')
        self.assertContains(r,'value="start"')
        from .models import LearningGroup
        tomorrow=timezone.localdate()+timedelta(days=1)
        LearningGroup.objects.filter(pk=self.g.pk).update(start_on=tomorrow,end_on=tomorrow)
        r=self.client.get(url)
        self.assertFalse(r.context['can_start'])
        self.assertNotContains(r,'value="start"')
        self.client.force_login(self.c.user)
        self.assertNotContains(self.client.get(url),'aria-label="Минимум для старта"')
        self.client.force_login(self.owner.user)
        self.act(self.owner,'cancel')
        self.assertNotContains(self.client.get(url),'aria-label="Минимум для старта"')
