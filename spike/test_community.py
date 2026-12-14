from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,InitiativeVote,GroupInterest,Gratitude,SupportTicket,InitiativeDecision
from . import community as c
from .services import apply,accept,confirm,Rejected
from .worker import run_tick

class CommunityTests(TransactionTestCase):
    def member(self,n,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,support_until=timezone.now()+timedelta(hours=8) if role=='central_admin' else None,user=get_user_model().objects.create_user(username=f'synthetic_{n}'))
    def setUp(self):
        self.a=self.member('a')
        self.b=self.member('b')
        self.admin=self.member('admin','central_admin')
    def test_vote_and_human_publication(self):
        item=c.propose(self.a.pk,'Idea','Synthetic terms')
        c.vote(self.b.pk,item.pk)
        c.vote(self.b.pk,item.pk)
        self.assertEqual(InitiativeVote.objects.count(),1)
        self.assertEqual(Listing.objects.count(),0)
        with self.assertRaises(Rejected): c.publish_task(self.b.pk,item.pk)
        with self.assertRaises(Rejected): c.publish_task(self.admin.pk,item.pk)
        l=c.publish_task(self.admin.pk,item.pk,'Synthetic public reason')
        self.assertEqual(c.publish_task(self.admin.pk,item.pk,'Retry').pk,l.pk)
        d=InitiativeDecision.objects.get(initiative=item)
        self.assertEqual((d.reason,d.votes_snapshot,d.reviewer_id),('Synthetic public reason',1,self.admin.pk))
        self.assertEqual((Listing.objects.count(),l.kind),(1,'freelance'))
        a=accept(apply(l.pk,self.b.pk).pk,self.admin.pk)
        confirm(a.pk,self.b.pk,1)
        confirm(a.pk,self.admin.pk,1)
        self.assertEqual(c.community_page(self.a.pk)['initiatives'][0]['task_state'],'completed')
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/community/'),'Выпуск новой версии не подтверждён.')
    def test_group_requires_active_interest_and_organizer(self):
        group=c.create_group(self.a.pk,'Study','Synthetic')
        members=[self.member(str(i)) for i in range(5)]
        for m in members: c.interest(m.pk,group.pk)
        c.interest(members[0].pk,group.pk)
        self.assertEqual(GroupInterest.objects.count(),5)
        members[0].active=False
        members[0].save()
        with self.assertRaises(Rejected): c.start_group(self.a.pk,group.pk)
        c.interest(self.b.pk,group.pk)
        with self.assertRaises(Rejected): c.start_group(self.admin.pk,group.pk)
        self.assertEqual(c.start_group(self.a.pk,group.pk).status,'started')
    def test_optional_gratitude(self):
        l=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        a=accept(apply(l.pk,self.b.pk).pk,self.a.pk)
        with self.assertRaises(Rejected): c.thank(self.a.pk,a.pk)
        confirm(a.pk,self.a.pk,1)
        confirm(a.pk,self.b.pk,1)
        c.thank(self.a.pk,a.pk)
        c.thank(self.a.pk,a.pk)
        with self.assertRaises(Rejected): c.thank(self.admin.pk,a.pk)
        self.assertEqual(Gratitude.objects.count(),1)
    def test_support_routing_and_scope(self):
        other=self.member('admin2','central_admin')
        first=c.report(self.a.pk,'complaint','PRIVATE-SYNTHETIC')
        second=c.report(self.b.pk,'technical','Synthetic issue')
        run_tick()
        first.refresh_from_db();second.refresh_from_db()
        self.assertNotEqual(first.assignee_id,second.assignee_id)
        self.assertEqual(c.tickets_for(self.b.pk)[0]['id'],second.pk)
        with self.assertRaises(Rejected): c.close_ticket(other.pk if first.assignee_id==self.admin.pk else self.admin.pk,first.pk)
        c.close_ticket(first.assignee_id,first.pk)
        first.refresh_from_db()
        self.assertEqual(first.status,'closed')
        # Revoked assignees are re-routed, not exposed to all admins.
        Member.objects.filter(pk=second.assignee_id).update(active=False)
        c.route_tickets()
        second.refresh_from_db()
        self.assertNotEqual(second.assignee_id,other.pk if first.assignee_id==self.admin.pk else self.admin.pk)
    def test_http_scope_and_csrf(self):
        from django.test import Client
        self.assertEqual(self.client.get('/community/').status_code,404)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.post('/community/new/initiative/',{'title':'Idea','description':'Synthetic'}).status_code,302)
        self.assertContains(self.client.get('/community/'),'Idea')
        item=c.report(self.b.pk,'support','PRIVATE-SYNTHETIC')
        self.assertNotContains(self.client.get('/support/'),'PRIVATE-SYNTHETIC')
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.a.user)
        self.assertEqual(csrf.post('/support/',{'category':'support','body':'Synthetic'}).status_code,403)

    def test_unassigned_when_no_eligible_admin(self):
        from .worker import health
        t=c.report(self.admin.pk,'complaint','Synthetic own report')
        self.assertEqual(c.route_tickets(),0)
        t.refresh_from_db()
        self.assertIsNone(t.assignee_id)
        self.assertEqual(health(timezone.now())['unrouted'],1)
        self.assertTrue(health(timezone.now())['attention'])
        other=self.member('next','central_admin')
        self.assertEqual(c.route_tickets(),1)
        t.refresh_from_db()
        self.assertEqual(t.assignee_id,other.pk)
        self.assertEqual(c.route_tickets(),0)

    def test_routing_skips_self_report_before_limit_and_requires_availability(self):
        own=c.report(self.admin.pk,'complaint','Own report')
        target=c.report(self.a.pk,'technical','Other report')
        self.assertEqual(c.route_tickets(limit=1),1)
        own.refresh_from_db();target.refresh_from_db()
        self.assertIsNone(own.assignee_id)
        self.assertEqual(target.assignee_id,self.admin.pk)
        from .rules import availability
        availability(self.admin.pk,False)
        another=c.report(self.b.pk,'support','Another report')
        self.assertEqual(c.route_tickets(limit=1),0)
        another.refresh_from_db()
        self.assertIsNone(another.assignee_id)

    def test_config_rate_and_withdraw(self):
        from .rules import rules,update_rules,BOUNDS
        data={k:getattr(rules(),k) for k in BOUNDS}
        data.update(group_min=2,initiative_daily=1,ticket_daily=1,ticket_capacity=1)
        with self.assertRaises(Rejected): update_rules(self.a.pk,0,data)
        update_rules(self.admin.pk,0,data)
        with self.assertRaises(Rejected): update_rules(self.admin.pk,0,data)
        item=c.propose(self.a.pk,'Idea','Synthetic')
        with self.assertRaises(c.RateLimited): c.propose(self.a.pk,'Another','Synthetic')
        c.vote(self.b.pk,item.pk)
        c.withdraw_vote(self.b.pk,item.pk)
        self.assertEqual(InitiativeVote.objects.count(),0)
        g=c.create_group(self.a.pk,'Group','Synthetic')
        c.interest(self.b.pk,g.pk);c.interest(self.admin.pk,g.pk)
        c.leave_group(self.b.pk,g.pk)
        with self.assertRaises(Rejected): c.start_group(self.a.pk,g.pk)
        c.interest(self.b.pk,g.pk)
        self.assertEqual(c.start_group(self.a.pk,g.pk).status,'started')
        c.report(self.a.pk,'support','First')
        with self.assertRaises(c.RateLimited): c.report(self.a.pk,'support','Second')
        c.report(self.b.pk,'support','Third')
        self.assertEqual(c.route_tickets(),1)
        self.assertEqual(c.route_tickets(),0)

    def test_vote_feedback_reflects_only_persisted_own_vote(self):
        from django.urls import reverse
        item=c.propose(self.a.pk,'Synthetic progress idea','Synthetic terms')
        self.client.force_login(self.b.user)
        url=reverse('community')
        self.assertNotContains(self.client.get(url),'Вы поддержали инициативу.')
        self.assertEqual(self.client.post(reverse('community_action',args=['vote',item.pk])).status_code,302)
        self.assertEqual(InitiativeVote.objects.filter(initiative=item,member=self.b).count(),1)
        self.assertContains(self.client.get(url),'Вы поддержали инициативу.')
        self.client.force_login(self.a.user)
        self.assertNotContains(self.client.get(url),'Вы поддержали инициативу.')
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.post(reverse('community_action',args=['unvote',item.pk])).status_code,302)
        self.assertFalse(InitiativeVote.objects.filter(initiative=item,member=self.b).exists())
        self.assertNotContains(self.client.get(url),'Вы поддержали инициативу.')
        self.assertFalse(Listing.objects.exists())

    def test_feedback_shortcut_and_committed_one_shot_receipt(self):
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/'),'href="/support/#feedback-form"')
        page=self.client.get('/support/')
        self.assertEqual(page.context['form'].initial['category'],'suggestion')
        self.assertNotContains(page,'feedback-receipt')
        bad=self.client.post('/support/',{'category':'invalid','body':'Synthetic'})
        self.assertNotContains(bad,'feedback-receipt')
        self.assertEqual(SupportTicket.objects.count(),0)
        response=self.client.post('/support/',{'category':'suggestion','body':'Synthetic feedback'})
        self.assertRedirects(response,'/support/',fetch_redirect_response=False)
        self.assertEqual(SupportTicket.objects.filter(author=self.a,body='Synthetic feedback').count(),1)
        self.assertContains(self.client.get('/support/'),'feedback-receipt')
        self.assertNotContains(self.client.get('/support/'),'feedback-receipt')
        self.client.force_login(self.b.user)
        self.assertNotContains(self.client.get('/support/'),'Synthetic feedback')
        self.client.logout()
        self.assertEqual(self.client.get('/support/').status_code,404)

    def test_feedback_final_reply_scope_notice_and_replay(self):
        from .models import Notification,AdminAction
        from .notifications import notice_destination
        from .privacy import export_section
        ticket=c.report(self.a.pk,'suggestion','Synthetic improvement')
        other=self.member('reply_other','central_admin')
        SupportTicket.objects.filter(pk=ticket.pk).update(assignee=self.admin)
        url=f'/community/action/reply_close/{ticket.pk}/'
        target=f'/support/?ticket={ticket.pk}'
        for actor in (self.a,self.b,other):
            self.client.force_login(actor.user)
            self.assertEqual(self.client.post(url,{'reply':'Unauthorized reply'}).status_code,404)
        self.assertEqual(self.client.get(target).status_code,404)
        self.client.force_login(self.admin.user)
        self.assertContains(self.client.get(target),'Ответить и закрыть')
        self.assertEqual(self.client.post(url,{'reply':'  '}).status_code,404)
        self.assertEqual(self.client.post(url,{'reply':'Synthetic response'}).status_code,302)
        self.assertEqual(self.client.post(url,{'reply':'Synthetic response'}).status_code,302)
        self.assertEqual(self.client.post(url,{'reply':'Changed response'}).status_code,404)
        ticket.refresh_from_db()
        self.assertEqual((ticket.status,ticket.final_reply),('closed','Synthetic response'))
        self.assertIsNotNone(ticket.replied_at)
        self.assertEqual(AdminAction.objects.filter(action='ticket_closed',object_id=ticket.pk).count(),1)
        notice=Notification.objects.get(member=self.a,kind='ticket_reply',object_id=ticket.pk)
        self.assertEqual(notice_destination(notice.kind,notice.object_id)[0],target)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(target),'Synthetic response')
        self.assertContains(self.client.get('/inbox/'),'Команда ответила на ваше обращение')
        self.assertEqual(export_section(self.a.user_id,'support',0)['rows'][0]['final_reply'],'Synthetic response')
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get(target).status_code,404)
        self.assertNotContains(self.client.get('/support/'),'Synthetic response')
        self.assertFalse(Notification.objects.filter(member=self.b,kind='ticket_reply').exists())

    def test_feedback_reply_csrf_and_special_case_boundary(self):
        from django.test import Client
        ticket=c.report(self.a.pk,'support','Synthetic help')
        SupportTicket.objects.filter(pk=ticket.pk).update(assignee=self.admin)
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin.user)
        url=f'/community/action/reply_close/{ticket.pk}/'
        self.assertEqual(csrf.post(url,{'reply':'Synthetic response'}).status_code,403)
        SupportTicket.objects.filter(pk=ticket.pk).update(category='dispute')
        with self.assertRaises(Rejected): c.close_ticket(self.admin.pk,ticket.pk,reply='Invalid shortcut')
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'open')
        self.assertEqual(ticket.final_reply,'')

    def test_feedback_nonce_exact_replay_conflict_and_scope(self):
        from uuid import uuid4
        from django.test import override_settings
        with override_settings(REQUIRE_FEEDBACK_NONCE=True):
            self.client.force_login(self.a.user)
            page=self.client.get('/support/')
            nonce=str(page.context['form'].initial['nonce'])
            original={'category':'suggestion','body':'Synthetic nonce feedback','nonce':nonce}
            self.assertContains(self.client.post('/support/',{'category':'suggestion','body':'Missing nonce'}),'errorlist')
            self.assertEqual(SupportTicket.objects.count(),0)
            for _ in range(2):
                self.assertEqual(self.client.post('/support/',original).status_code,302)
                self.assertContains(self.client.get('/support/'),'feedback-receipt')
            self.assertEqual(SupportTicket.objects.filter(author=self.a).count(),1)
            changed=self.client.post('/support/',dict(original,body='Changed synthetic text'))
            self.assertContains(changed,'Эта отправка уже использована')
            self.assertContains(changed,'Changed synthetic text')
            self.assertEqual(SupportTicket.objects.filter(author=self.a).count(),1)
            self.client.force_login(self.b.user)
            self.assertEqual(self.client.post('/support/',original).status_code,302)
            self.assertEqual(SupportTicket.objects.filter(author=self.b).count(),1)
            self.client.force_login(self.a.user)
            self.assertEqual(self.client.post('/support/',dict(original,nonce=str(uuid4()))).status_code,302)
            self.assertEqual(SupportTicket.objects.filter(author=self.a).count(),2)
