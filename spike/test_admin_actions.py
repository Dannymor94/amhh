from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase
from django.db import transaction
from .models import Member,AdminAction,OutboxEvent,RecoveryAction
from .rules import BOUNDS,rules,update_rules
from .services import Rejected,revoke_member
from .admin_actions import append

class AdminActionTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,role='central_admin',user=U.objects.create_user(username='synthetic_audit_admin'))
        self.b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_audit_member',is_staff=True,is_superuser=True))

    def test_audit_rules_atomic_scope_and_revocation(self):
        data={k:getattr(rules(),k) for k in BOUNDS}
        changed=data|{'ticket_capacity':21}
        with self.assertRaises(Rejected): update_rules(self.b.pk,0,changed)
        self.assertFalse(AdminAction.objects.exists())
        update_rules(self.a.pk,0,changed)
        item=AdminAction.objects.get()
        self.assertEqual(item.details,{'revision':1,'before':data,'after':changed})
        with self.assertRaises(Rejected): update_rules(self.a.pk,0,changed)
        self.assertEqual(AdminAction.objects.count(),1)
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                update_rules(self.a.pk,1,data)
                raise RuntimeError('rollback')
        self.assertEqual(AdminAction.objects.count(),1)
        self.assertEqual(rules().revision,1)
        revoke_member(self.a.pk,self.b.pk)
        self.assertEqual(AdminAction.objects.filter(action='membership_revoked',object_id=self.b.pk).count(),1)
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get('/operations/audit/').status_code,404)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/operations/audit/'),'Изменение правил автоматизации')
        self.assertEqual(self.client.post('/operations/audit/').status_code,405)

    def test_retry_http_scope_csrf_cas_and_no_payload(self):
        event=OutboxEvent.objects.create(key='PRIVATE-KEY',kind='agreement.completed',payload={'private':'PRIVATE-PAYLOAD'},status='failed',error_code='transient',token=4,attempts=5)
        unsupported=OutboxEvent.objects.create(key='PRIVATE-KEY-2',kind='PRIVATE-KIND',status='failed',error_code='PRIVATE-ERROR')
        url=f'/operations/failures/{event.pk}/retry/'
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get('/operations/failures/').status_code,404)
        self.assertEqual(self.client.post(url,{'token':4}).status_code,404)
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.a.user)
        response=c.get('/operations/failures/')
        self.assertNotContains(response,'PRIVATE-')
        self.assertEqual(c.post(url,{'token':4}).status_code,403)
        token=c.cookies['csrftoken'].value
        self.assertEqual(c.post(url,{'token':3},HTTP_X_CSRFTOKEN=token).status_code,404)
        self.assertEqual(c.post(f'/operations/failures/{unsupported.pk}/retry/',{'token':0},HTTP_X_CSRFTOKEN=token).status_code,404)
        self.assertEqual(c.post(url,{'token':4},HTTP_X_CSRFTOKEN=token).status_code,302)
        event.refresh_from_db()
        self.assertEqual((event.status,event.token,event.attempts),('pending',4,0))
        self.assertEqual(c.post(url,{'token':4},HTTP_X_CSRFTOKEN=token).status_code,404)
        self.assertEqual(RecoveryAction.objects.count(),1)
        self.assertEqual(AdminAction.objects.filter(action='event_retry').count(),1)

    def test_reject_unstructured_audit(self):
        with transaction.atomic():
            with self.assertRaises(ValueError): append(self.a.pk,'ticket_closed',1,{'body':'PRIVATE'})
        self.assertFalse(AdminAction.objects.exists())
