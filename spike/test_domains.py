from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member, Listing, OutboxEvent, Confirmation, TermsRevision, TermsApproval
from .services import apply, accept, confirm, propose_terms, approve_terms, decline_terms, Rejected

class DomainTests(TransactionTestCase):
    def setUp(self):
        self.owner=Member.objects.create(active=True,unit=1)
        self.worker=Member.objects.create(active=True,unit=2)
        self.other=Member.objects.create(active=True,unit=2)
    def agreement(self,kind='freelance',capacity=1):
        listing=Listing.objects.create(owner=self.owner,kind=kind,capacity=capacity,description='original',expires_at=timezone.now()+timedelta(days=1))
        return accept(apply(listing.pk,self.worker.pk).pk,self.owner.pk)
    def test_employment_evidence_is_not_freelance(self):
        a=self.agreement('work',2)
        with self.assertRaises(Rejected): confirm(a.pk,self.owner.pk,1,'accepted')
        with self.assertRaises(Rejected): confirm(a.pk,self.worker.pk,1,'hired')
        self.assertEqual(confirm(a.pk,self.owner.pk,1,'hired').status,'active')
        self.assertEqual(confirm(a.pk,self.worker.pk,1,'started').status,'completed')
        self.assertEqual(OutboxEvent.objects.get().payload['result'],'employment_started')
        # A second hire is still possible.
        second=accept(apply(a.application.listing_id,self.other.pk).pk,self.owner.pk)
        self.assertNotEqual(second.pk,a.pk)
    def test_learning_separate_evidence_and_capacity(self):
        a=self.agreement('learning',2)
        b=accept(apply(a.application.listing_id,self.other.pk).pk,self.owner.pk)
        with self.assertRaises(Rejected): confirm(a.pk,self.owner.pk,1,'accepted')
        confirm(a.pk,self.owner.pk,1,'delivered')
        self.assertEqual(confirm(a.pk,self.worker.pk,1,'attended').status,'completed')
        b.refresh_from_db()
        self.assertEqual(b.status,'active')
        self.assertEqual(OutboxEvent.objects.get().payload['result'],'learning_completed')
    def test_amendment_needs_two_fresh_approvals_and_outcomes(self):
        a=self.agreement()
        confirm(a.pk,self.owner.pk,1)
        proposal=propose_terms(a.pk,self.worker.pk,1,'new terms')
        self.assertEqual(proposal.revision,2)
        with self.assertRaises(Rejected): confirm(a.pk,self.worker.pk,1)
        with self.assertRaises(Rejected): confirm(a.pk,self.worker.pk,2)
        with self.assertRaises(Rejected): approve_terms(a.pk,self.other.pk,2)
        self.assertEqual(approve_terms(a.pk,self.worker.pk,2).status,'amending')
        self.assertEqual(approve_terms(a.pk,self.worker.pk,2).status,'amending')
        self.assertEqual(TermsApproval.objects.count(),1)
        approved=approve_terms(a.pk,self.owner.pk,2)
        self.assertEqual((approved.status,approved.terms),('active','new terms'))
        self.assertEqual(confirm(a.pk,self.worker.pk,2).status,'active')
        self.assertEqual(confirm(a.pk,self.owner.pk,2).status,'completed')
        self.assertEqual(OutboxEvent.objects.count(),1)
        self.assertEqual(Confirmation.objects.count(),3)
    def test_declined_amendment_preserves_terms_and_invalidates_old_confirmation(self):
        a=self.agreement()
        confirm(a.pk,self.owner.pk,1)
        propose_terms(a.pk,self.owner.pk,1,'different')
        declined=decline_terms(a.pk,self.worker.pk,2)
        self.assertEqual((declined.status,declined.terms,declined.revision),('active','original',3))
        self.assertEqual(TermsRevision.objects.get().status,'declined')
        with self.assertRaises(Rejected): approve_terms(a.pk,self.owner.pk,2)
        self.assertEqual(confirm(a.pk,self.worker.pk,3).status,'active')
