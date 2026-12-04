from pathlib import Path
from tempfile import TemporaryDirectory
from django.test import SimpleTestCase
from ops.backup_inventory import inventory,require_capacity,CAP

class BackupInventoryTests(SimpleTestCase):
    def create(self,folder,n):
        path=folder/f'amhh-stage-20261204T0000{n:02d}Z-0123456789abcdef.dump'
        path.write_bytes(b'synthetic')
        path.chmod(0o600)
        return path
    def test_exact_filename_cap_and_no_pruning(self):
        with TemporaryDirectory() as directory:
            folder=Path(directory)
            for n in range(CAP-1): self.create(folder,n)
            (folder/'unrelated.txt').write_text('preserve')
            self.assertEqual(require_capacity(folder)['remaining_slots'],1)
            self.create(folder,CAP-1)
            before={p.name:p.read_bytes() for p in folder.iterdir()}
            result=inventory(folder)
            self.assertEqual(result['count'],CAP)
            self.assertFalse(result['can_create'])
            self.assertEqual(result['unknown_files'],1)
            with self.assertRaises(RuntimeError): require_capacity(folder)
            self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()},before)
    def test_unsafe_archive_blocks_backup(self):
        with TemporaryDirectory() as directory:
            folder=Path(directory)
            path=self.create(folder,0)
            path.chmod(0o644)
            self.assertEqual(inventory(folder)['unsafe_archives'],1)
            with self.assertRaises(RuntimeError): require_capacity(folder)
            path.unlink()
            path.symlink_to(folder/'missing')
            self.assertFalse(inventory(folder)['can_create'])
