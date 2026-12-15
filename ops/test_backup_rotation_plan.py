import hashlib
import unittest
from ops.backup_rotation_plan import Archive, CAP, plan_rotation


def archive(n):
    sha = hashlib.sha256(str(n).encode()).hexdigest()
    return Archive(f"amhh-prod-20261201T0000{n:02d}Z-{sha[:16]}.dump", sha, 128)


class RotationTests(unittest.TestCase):
    def test_twenty_cycles(self):
        local, vault = [], []
        for n in range(20):
            self.assertLess(len(local), CAP)
            item = archive(n)
            local.append(item)
            vault.append(item)
            plan = plan_rotation(local, vault)
            local = [a for a in local if a.name not in plan['candidates']]
            self.assertLessEqual(len(local), 7)
        self.assertEqual(local, vault[-7:])

    def test_missing_latest_blocks_all_pruning(self):
        rows = [archive(n) for n in range(CAP)]
        p = plan_rotation(rows, rows[:-1])
        self.assertFalse(p['room_after_plan'])
        self.assertEqual(p['candidates'], ())

    def test_missing_old_receipt_and_pin_preserved(self):
        rows = [archive(n) for n in range(CAP)]
        p = plan_rotation(rows, rows[1:], pinned=[rows[1].name])
        self.assertEqual(p['candidates'], tuple(a.name for a in rows[2:7]))
        self.assertEqual(p['remaining'], 9)

    def test_receipt_size_mismatch(self):
        rows = [archive(n) for n in range(CAP)]
        old = rows[0]
        wrong = Archive(old.name, old.sha256, old.size + 1)
        p = plan_rotation(rows, [wrong, *rows[1:]])
        self.assertNotIn(old.name, p['candidates'])

    def test_all_pinned_blocks_capacity(self):
        rows = [archive(n) for n in range(CAP)]
        p = plan_rotation(rows, rows, pinned=[a.name for a in rows])
        self.assertEqual(p['status'], 'capacity_blocked')
        self.assertFalse(p['room_after_plan'])

    def test_vault_outage_no_pruning(self):
        rows = [archive(n) for n in range(CAP)]
        self.assertFalse(plan_rotation(rows, [])['room_after_plan'])
        self.assertEqual(plan_rotation(rows, [])['candidates'], ())

    def test_invalid_inputs(self):
        a = archive(0)
        for rows, pins, keep in [([a, a], [], 7), ([a], ['unknown'], 7),
                                 ([a], [], 14), ([Archive(a.name, 'f'*64, 128)], [], 7),
                                 ([Archive(a.name, a.sha256, 0)], [], 7)]:
            with self.subTest(rows=rows, pins=pins, keep=keep):
                with self.assertRaises(ValueError):
                    plan_rotation(rows, [a], pinned=pins, keep=keep)


if __name__ == '__main__':
    unittest.main()
