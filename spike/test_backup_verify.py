from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import os
from unittest.mock import patch
from django.test import SimpleTestCase
from ops.backup_verify import verify

class BackupVerifyTests(SimpleTestCase):
    def test_receipt_requires_full_expected_hash_and_safe_archive(self):
        with TemporaryDirectory() as directory:
            data=b'synthetic archive'
            digest=hashlib.sha256(data).hexdigest()
            p=Path(directory)/f'amhh-stage-20260101T000000Z-{digest[:16]}.dump'
            p.write_bytes(data);p.chmod(0o600)
            with patch('ops.backup_verify.subprocess.run') as catalog:
                result=verify(p,digest)
                self.assertEqual(result,{'file':p.name,'sha256':digest,'bytes':len(data),'catalog_verified':True})
                self.assertEqual(catalog.call_args.args[0],['pg_restore','--list'])
                self.assertNotIn('PGPASSWORD',catalog.call_args.kwargs['env'])
                with self.assertRaises(ValueError): verify(p,digest[:16]+'0'*48)
                p.write_bytes(b'changed')
                with self.assertRaises(ValueError): verify(p,digest)
                self.assertEqual(catalog.call_count,1)
    def test_reject_symlink_and_insecure_mode(self):
        with TemporaryDirectory() as directory:
            data=b'synthetic archive'
            digest=hashlib.sha256(data).hexdigest()
            p=Path(directory)/f'amhh-stage-20260101T000000Z-{digest[:16]}.dump'
            source=Path(directory)/'source'
            source.write_bytes(data);source.chmod(0o600)
            p.symlink_to(source)
            with self.assertRaises(OSError): verify(p,digest)
            p.unlink()
            p.write_bytes(data);p.chmod(0o644)
            with self.assertRaises(ValueError): verify(p,digest)
