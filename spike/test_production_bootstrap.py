from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError,ImproperlyConfigured
from django.test import TransactionTestCase,SimpleTestCase
from unittest.mock import patch
from types import SimpleNamespace
from .models import Member
from .production_bootstrap import initial_admin
from .production_preparation import require_offline_host
from .services import Rejected

class BootstrapTests(TransactionTestCase):
    def test_initial_admin_only_once_and_no_django_privilege(self):
        with self.assertRaises(Rejected):
            initial_admin('Operator','owner','Quartz!River-8396','different')
        with self.assertRaises(ValidationError):
            initial_admin('Operator','owner','short','short')
        self.assertFalse(Member.objects.exists())
        self.assertFalse(get_user_model().objects.exists())
        admin=initial_admin('Operator','owner','Quartz!River-8396','Quartz!River-8396')
        self.assertTrue(admin.active)
        self.assertEqual(admin.role,'central_admin')
        self.assertFalse(admin.user.is_staff or admin.user.is_superuser)
        self.assertTrue(admin.user.check_password('Quartz!River-8396'))
        with self.assertRaises(Rejected):
            initial_admin('Other','other','Copper!Cloud-7396','Copper!Cloud-7396')
        self.assertEqual(Member.objects.count(),1)

    def test_existing_unlinked_user_refuses_bootstrap(self):
        get_user_model().objects.create_user(username='prior')
        with self.assertRaises(Rejected):
            initial_admin('Operator','owner','Quartz!River-8396','Quartz!River-8396')
        self.assertFalse(Member.objects.exists())

class OfflineContractTests(SimpleTestCase):
    def test_only_dedicated_native_context(self):
        env={'AMHH_PRODUCTION_MODE':'offline-preparation','PGHOST':'127.0.0.1','PGPORT':'5432','AMHH_PRODUCTION_ORIGIN':'https://amhh.vnedrum.ru'}
        with patch('spike.production_preparation.os.geteuid',return_value=1001),patch('spike.production_preparation.pwd.getpwuid',return_value=SimpleNamespace(pw_name='amhh')):
            require_offline_host(env)
            for change in ({'AMHH_PRODUCTION_MODE':'real'},{'GITHUB_ACTIONS':'true'},{'AMHH_PRODUCTION_LAB':'synthetic-only'},{'PGHOST':'db.example.test'},{'AMHH_PRODUCTION_ORIGIN':'https://amhh-stage.vnedrum.ru'}):
                with self.subTest(change=change),self.assertRaises(ImproperlyConfigured):
                    require_offline_host(dict(env,**change))
        with patch('spike.production_preparation.os.geteuid',return_value=0):
            with self.assertRaises(ImproperlyConfigured): require_offline_host(env)
