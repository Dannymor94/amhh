from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Application,Agreement,OutboxEvent,Skill,Notification
from .services import apply,accept,confirm,decide_application,propose_terms,approve_terms,Rejected
from .account import publish
from .market_contract import INTENTS,EVIDENCE
from .search import discover,visible_listing
from .conversations import thread

class MarketTests(TransactionTestCase):
    def setUp(self):
        self.a=Member.objects.create(active=True,unit=1)
        self.b=Member.objects.create(active=True,unit=2)
        self.c=Member.objects.create(active=True,unit=3)
    def listing(self,intent,actor=None,**extra):
        data={'kind':INTENTS[intent][0],'intent':intent,'title':'Synthetic','description':'Original terms','capacity':1,'skills':['python']}
        return publish((actor or self.a).pk,data|extra)
    def test_six_intents_and_snapshot_roles(self):
        for intent,(kind,side,owner,applicant) in INTENTS.items():
            l=self.listing(intent)
            g=accept(apply(l.pk,self.b.pk,'Reply').pk,self.a.pk)
            self.assertEqual((g.owner_role,g.applicant_role,g.initial_terms),(owner,applicant,'Original terms'))
            self.assertEqual(thread(g.pk,self.a.pk)['evidence'],EVIDENCE[owner])
            self.assertEqual(thread(g.pk,self.b.pk)['evidence'],EVIDENCE[applicant])
            if EVIDENCE[owner]!=EVIDENCE[applicant]:
                with self.assertRaises(Rejected): confirm(g.pk,self.a.pk,1,EVIDENCE[applicant])
            self.assertEqual(confirm(g.pk,self.a.pk,1,EVIDENCE[owner]).status,'active')
            self.assertEqual(confirm(g.pk,self.b.pk,1,EVIDENCE[applicant]).status,'completed')
        self.assertEqual(OutboxEvent.objects.count(),6)
    def test_initial_terms_survive_amendment(self):
        l=self.listing('seek_job')
        g=accept(apply(l.pk,self.b.pk).pk,self.a.pk)
        propose_terms(g.pk,self.b.pk,1,'Changed')
        approve_terms(g.pk,self.a.pk,2); approve_terms(g.pk,self.b.pk,2)
        g.refresh_from_db()
        self.assertEqual((g.terms,g.initial_terms),('Changed','Original terms'))
    def test_capacity_reply_replay_and_visibility(self):
        l=self.listing('offer_service')
        app=apply(l.pk,self.b.pk,'Reply')
        self.assertEqual(apply(l.pk,self.b.pk,'Reply').pk,app.pk)
        with self.assertRaises(Rejected): apply(l.pk,self.b.pk,'Different')
        accept(app.pk,self.a.pk)
        with self.assertRaises(Rejected): apply(l.pk,self.c.pk)
        self.assertEqual(apply(l.pk,self.b.pk,'Reply').pk,app.pk)
        self.assertEqual(discover(self.c.pk,'','freelance')['listings'],[])
        self.assertEqual(visible_listing(self.c.pk,l.pk)['free'],0)
    def test_reject_and_withdraw_scoped_and_terminal(self):
        l=self.listing('teach')
        app=apply(l.pk,self.b.pk,'Interested')
        with self.assertRaises(Rejected): decide_application(app.pk,self.c.pk,'reject')
        with self.assertRaises(Rejected): decide_application(app.pk,self.a.pk,'withdraw')
        self.assertEqual(decide_application(app.pk,self.a.pk,'reject').status,'rejected')
        decide_application(app.pk,self.a.pk,'reject')
        self.assertEqual(Notification.objects.filter(kind='application_rejected').count(),1)
        with self.assertRaises(Rejected): accept(app.pk,self.a.pk)
        other=apply(l.pk,self.c.pk)
        self.assertEqual(decide_application(other.pk,self.c.pk,'withdraw').status,'withdrawn')
        with self.assertRaises(Rejected): accept(other.pk,self.a.pk)
    def test_validated_publication_and_matching(self):
        with self.assertRaises(Rejected): self.listing('seek_job',title='   ')
        with self.assertRaises(Rejected): self.listing('seek_job',kind='learning')
        with self.assertRaises(Rejected): self.listing('seek_learning',format='remote')
        seed=self.listing('seek_learning',format='course')
        match=self.listing('teach',self.b,format='course')
        self.listing('teach',self.b,format='mentoring')
        self.listing('teach',self.a,format='course')
        self.listing('hire',self.b)
        self.assertEqual([x['id'] for x in visible_listing(self.a.pk,seed.pk)['matches']],[match.pk])
        self.assertEqual({x['intent'] for x in discover(self.a.pk,'','learning','demand')['listings']},{'seek_learning'})
        accept(apply(match.pk,self.c.pk).pk,self.b.pk)
        self.assertEqual(visible_listing(self.a.pk,seed.pk)['matches'],[])
