from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase,override_settings
from unittest.mock import patch
from types import SimpleNamespace
from .production_activation import validate_records,require_real_host,ORIGIN

class ActivationTests(SimpleTestCase):
    def setUp(self):
        self.marker={'revision':'a'*40,'status':'staged-offline-preparation','activated':False}
        self.policy={'version':'synthetic-v1','rules':'Synthetic rules only','privacy_notice':'Synthetic notice only','age_policy':'adult-only'}
        self.approval={'decision':'owner-approved-real-mvp','revision':'a'*40,'origin':ORIGIN,'policy':self.policy}
        self.env={'AMHH_PRODUCTION_MODE':'real-mvp','PGHOST':'127.0.0.1','PGPORT':'5432','AMHH_PRODUCTION_ORIGIN':ORIGIN}

    def test_release_policy_binding(self):
        self.assertEqual(validate_records(self.approval,self.marker),self.policy)
        for change in ({'revision':'b'*40},{'origin':'https://amhh-stage.vnedrum.ru'},{'decision':'pending'},{'policy':None},{'policy':dict(self.policy,age_policy='unknown')}):
            with self.subTest(change=change),self.assertRaises(ImproperlyConfigured):
                validate_records(dict(self.approval,**change),self.marker)
        with self.assertRaises(ImproperlyConfigured):
            validate_records(self.approval,dict(self.marker,status='staged-synthetic-only'))

    def test_no_ci_or_wrong_native_context(self):
        with patch('spike.production_activation.os.geteuid',return_value=1001),patch('spike.production_activation.pwd.getpwuid',return_value=SimpleNamespace(pw_name='amhh')),patch('spike.production_activation.read_root_json',side_effect=[self.approval,self.marker]):
            self.assertEqual(require_real_host(self.env),self.policy)
            for change in ({'GITHUB_ACTIONS':'true'},{'AMHH_PRODUCTION_LAB':'synthetic-only'},{'AMHH_PRODUCTION_MODE':'offline-preparation'},{'AMHH_PRODUCTION_ORIGIN':'https://amhh-stage.vnedrum.ru'}):
                with self.subTest(change=change),self.assertRaises(ImproperlyConfigured):
                    require_real_host(dict(self.env,**change))
        with patch('spike.production_activation.os.geteuid',return_value=1001),patch('spike.production_activation.pwd.getpwuid',return_value=SimpleNamespace(pw_name='amhh')),patch('spike.production_activation.read_root_json',side_effect=FileNotFoundError):
            with self.assertRaises(ImproperlyConfigured): require_real_host(self.env)

    def test_synthetic_banner_is_default_and_policy_is_not_public(self):
        self.assertContains(self.client.get('/login/'),'Только синтетические данные')
        self.assertEqual(self.client.get('/rules-and-privacy/').status_code,404)
        with override_settings(REAL_MVP=True,MVP_ADMISSION_REQUIRED=True,MVP_ADMISSION_POLICY=self.policy):
            login=self.client.get('/login/')
            self.assertNotContains(login,'Только синтетические данные')
            self.assertContains(login,'Правила и приватность')
            page=self.client.get('/rules-and-privacy/')
            self.assertContains(page,'Synthetic rules only')
            self.assertContains(page,'Synthetic notice only')
            self.assertContains(self.client.get('/register/'),'Мне исполнилось 18 лет')
