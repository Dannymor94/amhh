"""No database or network required; all configuration values are synthetic fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import SimpleTestCase, RequestFactory, override_settings
from .production_config import db_config, web_config
from .production_gate import ProductionProxyGate

class ProductionConfigTests(SimpleTestCase):
    def setUp(self):
        self.env={'PGDATABASE':'amhh','PGUSER':'amhh_app','PGPASSWORD':'fixture-db-value-1234567890',
                  'PGHOST':'127.0.0.1','PGPORT':'5432','PGSSLMODE':'disable',
                  'AMHH_PRODUCTION_ORIGIN':'https://amhh.example.test',
                  'AMHH_SECRET_KEY':'k'*51,'AMHH_PROXY_TOKEN':'p'*44}

    def test_role_split(self):
        runtime=db_config(self.env,purpose='runtime')
        self.assertEqual(runtime['ENGINE'],'spike.production_backend')
        self.assertEqual(runtime['CONN_MAX_AGE'],0)
        with self.assertRaises(ImproperlyConfigured):
            db_config(self.env,purpose='migration')
        other=dict(self.env,PGUSER='amhh_migrate')
        self.assertEqual(db_config(other,purpose='migration')['ENGINE'],'django.db.backends.postgresql')
        with self.assertRaises(ImproperlyConfigured):
            db_config(other,purpose='runtime')

    def test_invalid_database_configurations(self):
        for patch in ({'PGDATABASE':'amhh_stage'},{'PGUSER':'postgres'},
                      {'PGHOST':'db.example.test'},{'PGHOST':'127.0.0.1,other'},
                      {'PGPORT':'0'},{'PGPORT':'65536'},{'PGOPTIONS':'-c search_path=other'},
                      {'PGSERVICE':'other'},{'PGPASSWORD':'synthetic-only-fixture-password'},
                      {'PGSSLMODE':'require'}):
            with self.subTest(keys=tuple(patch)), self.assertRaises(ImproperlyConfigured):
                db_config(dict(self.env,**patch),purpose='runtime')
        with TemporaryDirectory() as folder:
            ca=Path(folder)/'ca.pem'
            ca.write_text('fixture only')
            env=dict(self.env,PGHOST='db.example.test',PGSSLMODE='verify-full',PGSSLROOTCERT=str(ca))
            self.assertEqual(db_config(env,purpose='runtime')['OPTIONS']['sslrootcert'],str(ca))
            ca.unlink()
            with self.assertRaises(ImproperlyConfigured):
                db_config(env,purpose='runtime')

    def test_web_config_rejects_noncanonical_origin_and_test_secrets(self):
        result=web_config(self.env)
        self.assertTrue(result['SESSION_COOKIE_SECURE'])
        self.assertTrue(result['CSRF_COOKIE_SECURE'])
        self.assertFalse(result['DEMO_ROLE_CHOOSER'])
        self.assertEqual(result['SECURE_REFERRER_POLICY'],'same-origin')
        for patch in ({'AMHH_PRODUCTION_ORIGIN':'http://amhh.example.test'},
                      {'AMHH_PRODUCTION_ORIGIN':'https://amhh.example.test/path'},
                      {'AMHH_PRODUCTION_ORIGIN':'https://amhh.example.test:443'},
                      {'AMHH_PRODUCTION_ORIGIN':'https://user@amhh.example.test'},
                      {'AMHH_PRODUCTION_ORIGIN':'https://amhh.example.test?x=1'},
                      {'AMHH_PRODUCTION_ORIGIN':'https://amhh.example.test:0'},
                      {'AMHH_SECRET_KEY':'synthetic'+'x'*50},
                      {'AMHH_PROXY_TOKEN':'k'*51}):
            with self.subTest(keys=tuple(patch)), self.assertRaises(ImproperlyConfigured):
                web_config(dict(self.env,**patch))

    def test_proxy_exact_origin_and_single_scheme(self):
        with override_settings(**web_config(self.env)):
            calls=[]
            gate=ProductionProxyGate(lambda request: calls.append(request) or HttpResponse('ok'))
            factory=RequestFactory()
            good={'HTTP_HOST':'amhh.example.test','HTTP_X_FORWARDED_PROTO':'https','HTTP_X_AMHH_PROXY':'p'*44}
            response=gate(factory.get('/',**good))
            self.assertEqual(response.status_code,200)
            self.assertEqual(response['Cache-Control'],'no-store')
            for patch in ({'HTTP_X_AMHH_PROXY':''},{'HTTP_X_FORWARDED_PROTO':'http'},
                          {'HTTP_X_FORWARDED_PROTO':'https,http'},
                          {'HTTP_HOST':'amhh.example.test:444'},
                          {'HTTP_HOST':'other.example.test'}):
                response=gate(factory.get('/',**dict(good,**patch)))
                self.assertEqual(response.status_code,403)
                self.assertEqual(response['Cache-Control'],'no-store')
            self.assertEqual(len(calls),1)
