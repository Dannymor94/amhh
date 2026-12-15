"""Compatibility of additive schema only, not permission to roll back live data."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone
from datetime import timedelta
from .models import Member,Invitation

class MVPAdditiveSchemaTests(TransactionTestCase):
    def test_pre_mvp_orm_insert_on_expanded_schema(self):
        apps=MigrationExecutor(connection).loader.project_state([('spike','0055_feedback_nonce')]).apps
        old_member=apps.get_model('spike','Member')
        old_invitation=apps.get_model('spike','Invitation')
        issuer=old_member.objects.create(active=True,unit=1,role='central_admin')
        invite=old_invitation.objects.create(issuer=issuer,unit=1,digest='a'*64,expires_at=timezone.now()+timedelta(days=7))
        member=Member.objects.get(pk=issuer.pk)
        row=Invitation.objects.get(pk=invite.pk)
        self.assertEqual((member.registration_policy_version,member.registration_policy_digest,member.registration_adult_declared),('','',False))
        self.assertEqual((row.admission_version,row.admission_digest,row.adult_declared),('','',False))
        self.assertIsNone(member.self_registered_at)
        self.assertIsNone(row.admission_at)
        old_member.objects.filter(pk=member.pk).update(active=False)
        self.assertFalse(Member.objects.get(pk=member.pk).active)
