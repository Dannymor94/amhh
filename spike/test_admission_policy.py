from django.core.exceptions import ImproperlyConfigured
from django.test import TransactionTestCase,SimpleTestCase,override_settings
from .admission_policy import current
from .membership import issue,register
from .models import Member,Invitation
from .services import Rejected
from .privacy import export_section

FIXTURE={'version':'synthetic-v1','rules':'Synthetic rules only','privacy_notice':'Synthetic notice only','age_policy':'adult-only'}
PASSWORD='Synthetic-only!493'

class AdmissionConfig(SimpleTestCase):
    @override_settings(MVP_ADMISSION_REQUIRED=True,MVP_ADMISSION_POLICY=None)
    def test_missing_policy_fails_closed(self):
        with self.assertRaises(ImproperlyConfigured): current()

@override_settings(MVP_ADMISSION_REQUIRED=True,MVP_ADMISSION_POLICY=FIXTURE)
class AdmissionEvidence(TransactionTestCase):
    def setUp(self):
        self.rep=Member.objects.create(active=True,unit=1,role='unit_representative')
        self.token=issue(self.rep.pk,1)
        self.data={'token':self.token,'username':'synthetic_policy_candidate','password1':PASSWORD,'password2':PASSWORD,
            'policy_digest':current()['digest'],'rules':'on','notice':'on','adult':'on'}

    def test_no_acknowledgement_or_stale_digest_does_not_consume_invite(self):
        for key in ('rules','notice','adult','policy_digest'):
            with self.subTest(key=key):
                data=dict(self.data)
                data.pop(key)
                self.assertEqual(self.client.post('/signup/',data).status_code,200)
                self.assertIsNone(Invitation.objects.get().used_by_id)
        with override_settings(MVP_ADMISSION_POLICY={**FIXTURE,'version':'synthetic-v2'}):
            self.assertEqual(self.client.post('/signup/',self.data).status_code,200)
            self.assertIsNone(Invitation.objects.get().used_by_id)
        with self.assertRaises(Rejected):
            register(self.token,'synthetic_direct_policy_bypass',PASSWORD)
        self.assertIsNone(Invitation.objects.get().used_by_id)

    def test_atomic_evidence_and_scoped_export(self):
        page=self.client.get('/signup/')
        self.assertContains(page,'Synthetic rules only')
        self.assertContains(page,'Synthetic notice only')
        self.assertContains(page,'Мне исполнилось 18 лет')
        self.assertContains(self.client.post('/signup/',self.data),'Заявка на членство')
        invite=Invitation.objects.get()
        self.assertFalse(invite.used_by.active)
        self.assertEqual(invite.admission_version,FIXTURE['version'])
        self.assertEqual(invite.admission_digest,current()['digest'])
        self.assertTrue(invite.adult_declared)
        self.assertIsNotNone(invite.admission_at)
        data=export_section(invite.used_by.user_id,'admission',0)['rows']
        self.assertEqual(len(data),1)
        self.assertEqual(data[0]['admission_version'],FIXTURE['version'])
        self.assertNotIn('digest',data[0])
        self.assertNotIn('issuer_id',data[0])
        self.assertNotIn(self.token,str(data))
