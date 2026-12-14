import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from . import production_host_preflight as base

HERE=Path(__file__).resolve().parent
SCRIPT=HERE/'amhh-preflight.py'
spec=importlib.util.spec_from_file_location('standalone_preflight',SCRIPT)
standalone=importlib.util.module_from_spec(spec)
spec.loader.exec_module(standalone)

class StandalonePreflightTests(unittest.TestCase):
    def test_exact_source_and_sql(self):
        text=SCRIPT.read_text()
        source=(HERE/'production_host_preflight.py').read_text()
        common=source[source.index('# Preliminary sizing'):source.index('def main():')]
        self.assertIn(common,text)
        self.assertEqual(standalone.DB_SQL,(HERE/'production_db_preflight.sql').read_text())

    def test_host_only_runs_without_dependencies(self):
        result=subprocess.run([sys.executable,str(SCRIPT),str(HERE)],capture_output=True,text=True,check=True,timeout=30)
        value=json.loads(result.stdout)
        self.assertEqual(value['database_check'],'not_requested')
        self.assertIn('DBA_REPORT_MISSING',value['findings'])
        self.assertFalse(value['changes_performed'])
        self.assertFalse(value['installation_authorized'])

    def test_explicit_query_ignores_ambient_pg_settings(self):
        fixture={'report_version':1,'server_version_num':170012,'other_app_dbs_with_public_connect':0,'target_exists':False}
        with patch.dict(os.environ,{'PGHOST':'wrong.example','PGUSER':'wrong','PGPASSWORD':'secret','PGOPTIONS':'unsafe'}):
            with patch.object(standalone.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(fixture),'')) as mock:
                self.assertEqual(standalone.local_report(),fixture)
        args,kw=mock.call_args
        self.assertEqual(args[0],['psql','-X','-w','-qAt','-v','ON_ERROR_STOP=1','-h','/var/run/postgresql','-p','5432','-d','postgres'])
        self.assertEqual(kw['input'],standalone.DB_SQL)
        self.assertEqual({k:v for k,v in kw['env'].items() if k.startswith('PG')},{'PGCONNECT_TIMEOUT':'5','PGPASSFILE':'/dev/null'})
        self.assertEqual(kw['timeout'],15)
        self.assertNotIn('secret',json.dumps(standalone.safe_db_facts(dict(fixture,other='secret'))))

    def test_local_failure_is_sanitized(self):
        with patch.object(sys,'argv',[str(SCRIPT),str(HERE),'--local-db']),patch.object(standalone,'local_report',side_effect=subprocess.CalledProcessError(1,['psql'],stderr='private diagnostics')),patch.object(standalone,'host_facts',return_value={}):
            from io import StringIO
            with patch('sys.stdout',new_callable=StringIO) as out:
                standalone.main()
                result=json.loads(out.getvalue())
                self.assertNotIn('private diagnostics',out.getvalue())
        self.assertEqual(result['database_check'],'local_query_unavailable')
        self.assertFalse(result['installation_authorized'])
