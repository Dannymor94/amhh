from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import SimpleTestCase
from ops.alert_probe import tick,load,endpoint,deliver

class AlertProbeTests(SimpleTestCase):
    def test_state_transitions_and_durable_retry(self):
        with TemporaryDirectory() as directory:
            p=Path(directory)
            calls=[]
            def failed(event):
                calls.append(event)
                return False
            def success(event):
                calls.append(event)
                return True
            self.assertTrue(tick(p,lambda:'healthy',success))
            self.assertEqual(calls,[])
            self.assertFalse(tick(p,lambda:'attention',failed))
            first=calls[-1]
            self.assertEqual(first,load(p)['pending'])
            self.assertFalse(tick(p,lambda:'unavailable',failed))
            self.assertEqual(calls[-1],first)
            self.assertTrue(tick(p,lambda:'unavailable',success))
            self.assertEqual(calls[-1],first)
            self.assertTrue(tick(p,lambda:'unavailable',success))
            self.assertEqual(calls[-1]['state'],'unavailable')
            self.assertNotEqual(calls[-1]['id'],first['id'])
            before=len(calls)
            self.assertTrue(tick(p,lambda:'unavailable',success))
            self.assertEqual(len(calls),before)
            self.assertTrue(tick(p,lambda:'healthy',success))
            self.assertEqual(calls[-1]['state'],'healthy')
            self.assertEqual(load(p),{'delivered':'healthy','pending':None})
            self.assertEqual((p/'state.json').stat().st_mode&0o777,0o600)

    def test_corrupt_state_and_unsafe_file_fail_closed(self):
        with TemporaryDirectory() as directory:
            p=Path(directory)
            file=p/'state.json'
            file.write_text('broken')
            file.chmod(0o600)
            with self.assertRaises(ValueError): tick(p,lambda:'healthy',lambda e:True)
            file.unlink()
            file.symlink_to(p/'missing')
            with self.assertRaises(OSError): tick(p,lambda:'healthy',lambda e:True)

    def test_transport_https_only_no_ambient_proxy_and_generic_payload(self):
        for url in ('http://example.test/','https://user:pass@example.test/','https://example.test/#secret','https://'):
            with self.assertRaises(ValueError): endpoint(url)
        event={'id':'synthetic-id','source':'amhh-stage','state':'attention'}
        with patch('ops.alert_probe.build_opener') as build:
            opener=build.return_value
            opener.open.return_value.__enter__.return_value.status=204
            self.assertTrue(deliver('https://example.test/receiver',event))
            request=opener.open.call_args.args[0]
            self.assertEqual(request.get_method(),'POST')
            self.assertEqual(request.get_header('Idempotency-key'),'synthetic-id')
            self.assertEqual(request.data,b'{"id":"synthetic-id","source":"amhh-stage","state":"attention"}')
            self.assertEqual(build.call_args.args[0].proxies,{})
            self.assertIsNone(build.call_args.args[2].redirect_request())
            opener.open.side_effect=OSError('private transport failure')
            self.assertFalse(deliver('https://example.test/receiver',event))
