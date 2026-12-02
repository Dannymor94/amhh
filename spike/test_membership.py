from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from datetime import timedelta
from .models import Member,Invitation,MembershipDecision
from .membership import issue,register,decide,pending
from .services import Rejected

class MembershipFlow(TransactionTestCase):
    def setUp(self):
        self.rep=Member.objects.create(active=True,unit=1,role='unit_representative')
        self.other=Member.objects.create(active=True,unit=2,role='unit_representative')
    def test_invite_hash_one_use_and_scoped_approval(self):
        with self.assertRaises(Rejected): issue(self.rep.pk,2)
        token=issue(self.rep.pk,1)
        self.assertNotEqual(Invitation.objects.get().digest,token)
        m=register(token,'synthetic_candidate','Synthetic-only!493')
        self.assertFalse(m.active)
        with self.assertRaises(Rejected): register(token,'synthetic_duplicate','Synthetic-only!493')
        self.assertEqual(pending(self.other.pk),[])
        with self.assertRaises(Rejected): decide(self.other.pk,m.pk,True)
        self.assertTrue(self.client.login(username='synthetic_candidate',password='Synthetic-only!493'))
        self.assertEqual(self.client.get('/').status_code,404)
        decide(self.rep.pk,m.pk,True)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(MembershipDecision.objects.count(),1)
        self.assertEqual(pending(self.rep.pk),[])
    def test_expired_and_revoked_issuer(self):
        token=issue(self.rep.pk,1)
        Invitation.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(Rejected): register(token,'synthetic_expired','Synthetic-only!493')
        token=issue(self.rep.pk,1)
        self.rep.active=False
        self.rep.save()
        with self.assertRaises(Rejected): register(token,'synthetic_revoked','Synthetic-only!493')
