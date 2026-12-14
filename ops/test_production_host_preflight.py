import unittest
from .production_host_preflight import assess,db_assessment,MIN_DISK,MIN_MEMORY

class HostPreflightTests(unittest.TestCase):
    def setUp(self):
        self.host={'linux_x86_64':True,'python_313':True,'systemd_binary':True,
            'systemd_runtime':True,'clients':{'psql':16,'pg_dump':16,'pg_restore':16},
            'available_memory_bytes':MIN_MEMORY,'free_disk_bytes':MIN_DISK,
            'logical_cpus':2,'listening_ports':{'8015':False,'8016':False},
            'reserved_paths_present':[]}
        self.db={'report_version':1,'maintenance_database':True,'server_version_num':160012,
            'postgres_16_qualified':True,'target_exists':False,
            'roles':[{'name':'amhh_app','present':False},{'name':'amhh_migrate','present':False}],
            'other_app_dbs_with_public_connect':0,
            'capacity':{'max_connections':100,'superuser_reserved':3,'reserved':0,'client_connections':10}}

    def test_candidate_is_not_approval(self):
        result=assess(self.host,self.db)
        self.assertEqual(result['automatic_checks'],'candidate')
        self.assertEqual(result['findings'],[])
        self.assertEqual(result['db_snapshot_connection_headroom'],87)
        self.assertFalse(result['installation_authorized'])
        self.assertFalse(result['changes_performed'])
        self.assertTrue(result['manual_review_required'])

    def test_missing_and_conflicting_db_reports(self):
        self.assertIn('DBA_REPORT_MISSING',assess(self.host)['findings'])
        for patch,code in [
            ({'target_exists':True},'TARGET_EXISTS_OR_UNKNOWN_REVIEW'),
            ({'roles':[{'name':'amhh_app','present':True},{'name':'amhh_migrate','present':False}]},'RESERVED_ROLE_EXISTS_OR_UNKNOWN_REVIEW'),
            ({'other_app_dbs_with_public_connect':1},'NEIGHBOR_PUBLIC_CONNECT_REVIEW'),
            ({'server_version_num':180000},'DB_MAJOR_UNQUALIFIED'),
            ({'capacity':{'max_connections':100,'superuser_reserved':3,'reserved':0,'client_connections':95}},'DB_CONNECTION_HEADROOM_REVIEW')]:
            with self.subTest(code=code):
                self.assertIn(code,assess(self.host,dict(self.db,**patch))['findings'])

    def test_host_conflicts_and_unavailable_facts(self):
        result=assess(dict(self.host,free_disk_bytes=0,available_memory_bytes=None,
            listening_ports={'8015':True,'8016':False},reserved_paths_present=['/opt/projects/amhh'],
            clients={'psql':18,'pg_dump':18,'pg_restore':18}),self.db)
        self.assertEqual(result['automatic_checks'],'review')
        for code in ('FREE_DISK_BYTES_REVIEW','AVAILABLE_MEMORY_BYTES_REVIEW','UPSTREAM_PORT_REVIEW',
                     'RESERVED_PATH_OWNERSHIP_REVIEW','PG16_CLIENTS_REVIEW'):
            self.assertIn(code,result['findings'])
        self.assertFalse(result['installation_authorized'])

if __name__=='__main__':
    unittest.main()
