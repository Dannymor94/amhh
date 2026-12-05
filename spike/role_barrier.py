"""RC2 request/role-change barrier, before Django session authentication.

All HTTP requests hold a shared transaction advisory lock; handover POST
holds the exclusive lock. Fail quickly rather than queueing requests.
Only role-changing service takes exclusive lock outside HTTP as well.
"""
from django.db import connection,transaction,DatabaseError
from .request_budget import refuse

ROLE_LOCK=7412218

def try_role_lock(*,exclusive):
    if not connection.in_atomic_block:
        raise RuntimeError('role barrier requires transaction')
    sql='SELECT pg_try_advisory_xact_lock(%s)' if exclusive else 'SELECT pg_try_advisory_xact_lock_shared(%s)'
    with connection.cursor() as cur:
        cur.execute(sql,[ROLE_LOCK])
        return cur.fetchone()[0]

class RoleBarrier:
    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        exclusive=request.method=='POST' and request.path_info=='/membership/handover/'
        try:
            with transaction.atomic():
                if not try_role_lock(exclusive=exclusive):
                    return refuse(503,'Выполняется другое действие. Повторите запрос позже.',2)
                response=self.get_response(request)
                if response.streaming:
                    # No candidate route is streaming; do not allow work
                    # after releasing the barrier.
                    response.close()
                    transaction.set_rollback(True)
                    return refuse(503,'Сервис временно недоступен.',2)
                if response.status_code>=500:
                    transaction.set_rollback(True)
                return response
        except DatabaseError:
            return refuse(503,'Сервис временно недоступен.',5)
