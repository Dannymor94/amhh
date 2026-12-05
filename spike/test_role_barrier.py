from concurrent.futures import ThreadPoolExecutor
from django.db import connection,connections,transaction
from django.http import HttpResponse
from django.test import RequestFactory,TransactionTestCase
from .role_barrier import RoleBarrier,try_role_lock

class RoleBarrierTests(TransactionTestCase):
    def test_conflicting_requests_rejected_before_downstream_authentication(self):
        calls=[]
        def attempt(path,method):
            try:
                request=RequestFactory().generic(method,path)
                def downstream(req):
                    calls.append(path)
                    return HttpResponse('ok')
                return RoleBarrier(downstream)(request).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.assertTrue(try_role_lock(exclusive=False))
                self.assertEqual(pool.submit(attempt,'/membership/handover/','POST').result(timeout=10),503)
                self.assertEqual(pool.submit(attempt,'/me/','GET').result(timeout=10),200)
            with transaction.atomic():
                self.assertTrue(try_role_lock(exclusive=True))
                self.assertEqual(pool.submit(attempt,'/operations/','GET').result(timeout=10),503)
            self.assertEqual(pool.submit(attempt,'/membership/handover/','POST').result(timeout=10),200)
        self.assertEqual(calls,['/me/','/membership/handover/'])

    def test_exclusive_service_lock_can_be_reacquired_inside_http_barrier(self):
        request=RequestFactory().post('/membership/handover/')
        def downstream(req):
            self.assertTrue(connection.in_atomic_block)
            self.assertTrue(try_role_lock(exclusive=True))
            return HttpResponse('ok')
        self.assertEqual(RoleBarrier(downstream)(request).status_code,200)
        self.assertFalse(connection.in_atomic_block)
