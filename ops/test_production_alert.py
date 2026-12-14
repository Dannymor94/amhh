import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from .alert_probe import tick,load
from .production_alert import observe,SOURCE
from .health_probe import COUNTS,FLAGS

class ProductionAlertTests(unittest.TestCase):
    def test_delivery_retry_and_recovery(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)
            sent=[]
            def send(event):
                sent.append(event)
                return len(sent)>1
            self.assertTrue(tick(path,lambda:'healthy',send,source=SOURCE))
            self.assertEqual(sent,[])
            self.assertFalse(tick(path,lambda:'unavailable',send,source=SOURCE))
            pending=load(path,source=SOURCE)['pending']
            self.assertEqual(pending,sent[0])
            self.assertEqual(pending['source'],SOURCE)
            with self.assertRaises(ValueError):
                load(path)
            self.assertTrue(tick(path,lambda:'unavailable',send,source=SOURCE))
            self.assertEqual(sent[0],sent[1])
            self.assertTrue(tick(path,lambda:'unavailable',send,source=SOURCE))
            self.assertEqual(len(sent),2)
            self.assertTrue(tick(path,lambda:'healthy',send,source=SOURCE))
            self.assertEqual(sent[-1]['state'],'healthy')
            self.assertNotEqual(sent[-1]['id'],sent[0]['id'])
            self.assertTrue(tick(path,lambda:'healthy',send,source=SOURCE))
            self.assertEqual(len(sent),3)

    def test_health_observation_fail_closed(self):
        healthy={**dict.fromkeys(COUNTS,0),**dict.fromkeys(FLAGS,False)}
        attention=dict(healthy,attention=True,stale=True)
        with patch.dict('os.environ',{'DJANGO_SETTINGS_MODULE':'spike.production_settings'}):
            for code,payload,expected in [(0,healthy,'healthy'),(2,attention,'attention'),
                    (1,healthy,'unavailable'),(0,attention,'unavailable'),(0,{},'unavailable')]:
                with self.subTest(code=code,expected=expected),patch('subprocess.run',return_value=subprocess.CompletedProcess([],code,json.dumps(payload),'')):
                    self.assertEqual(observe(),expected)
            with patch('subprocess.run',side_effect=subprocess.TimeoutExpired([],10)):
                self.assertEqual(observe(),'unavailable')

    def test_legacy_stage_default(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)
            self.assertFalse(tick(path,lambda:'attention',lambda event:False))
            self.assertEqual(load(path)['pending']['source'],'amhh-stage')
            self.assertTrue(tick(path,lambda:'attention',lambda event:True))
            self.assertEqual(load(path)['delivered'],'attention')

if __name__=='__main__':
    unittest.main()
