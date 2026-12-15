import unittest
from spike.policy import can_read, can_verify, can_complete
class PolicyTests(unittest.TestCase):
    def test_unconfirmed_denied(self): self.assertFalse(can_read(False,{1,2},1))
    def test_outsider_denied(self): self.assertFalse(can_read(True,{1,2},3))
    def test_participant_allowed(self): self.assertTrue(can_read(True,{1,2},2))
    def test_unit_scope(self): self.assertFalse(can_verify(True,'unit_representative',1,2))
    def test_unassigned_unit_not_authority(self): self.assertFalse(can_verify(True,'unit_representative',0,0))
    def test_unit_allowed(self): self.assertTrue(can_verify(True,'unit_representative',1,1))
    def test_inactive_admin(self): self.assertFalse(can_verify(False,'central_admin',1,2))
    def test_dispute(self): self.assertFalse(can_complete(kind='freelance',dispute=True,confirmations={1,2},required={1,2}))
    def test_partial(self): self.assertFalse(can_complete(kind='freelance',dispute=False,confirmations={1},required={1,2}))
    def test_bilateral(self): self.assertTrue(can_complete(kind='freelance',dispute=False,confirmations={1,2},required={1,2}))
    def test_other_domains_fail_closed(self): self.assertFalse(can_complete(kind='learning',dispute=False,confirmations={1,2},required={1,2}))
