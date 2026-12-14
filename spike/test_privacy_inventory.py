from django.test import SimpleTestCase
from unittest.mock import patch
from .privacy_inventory import inventory,GROUPS

class PrivacyInventoryTests(SimpleTestCase):
    def test_inventory_covers_managed_models_and_link_tables(self):
        rows=inventory()
        by_model={r['model']:r for r in rows}
        self.assertEqual(len(by_model),len(rows))
        self.assertIn('auth.User',by_model)
        self.assertIn('sessions.Session',by_model)
        self.assertIn('spike.Profile_skills',by_model)
        self.assertIn('final_reply',by_model['spike.SupportTicket']['fields'])
        self.assertIn('png',by_model['spike.Avatar']['fields'])
        self.assertEqual(by_model['spike.RecoveryCode']['category'],'credentials_and_abuse_controls')
        self.assertTrue(all('id' in r['fields'] or r['model']=='sessions.Session' for r in rows))

    def test_missing_classification_fails_closed(self):
        with patch.dict(GROUPS,{'account_and_membership':()}):
            with self.assertRaisesRegex(ValueError,'unclassified'):
                inventory()
