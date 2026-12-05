from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic,sleep
from django.db import connection,connections,transaction
from django.test import TransactionTestCase
from .models import Member
from .community import create_group,interest,start_group
from .services import revoke_member,Rejected

class GroupRevocationRace(TransactionTestCase):
    def test_revocation_commits_before_group_start(self):
        organizer=Member.objects.create(active=True,unit=1)
        rep=Member.objects.create(active=True,unit=2,role='unit_representative')
        group=create_group(organizer.pk,'Synthetic group','Synthetic')
        members=[Member.objects.create(active=True,unit=2) for _ in range(5)]
        for m in members: interest(m.pk,group.pk)
        started=Queue()
        def contender():
            try:
                with connections['default'].cursor() as cur:
                    cur.execute("SET lock_timeout = '10s'")
                    cur.execute("SELECT pg_backend_pid()")
                    started.put(cur.fetchone()[0])
                try: start_group(organizer.pk,group.pk)
                except Rejected: return 'denied'
                return 'started'
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                revoke_member(rep.pk,members[0].pk)
                future=pool.submit(contender)
                pid=started.get(timeout=5)
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_backend_pid()")
                    blocker=cur.fetchone()[0]
                    deadline=monotonic()+5
                    while monotonic()<deadline:
                        cur.execute("SELECT pg_blocking_pids(%s)",[pid])
                        if blocker in cur.fetchone()[0]: break
                        sleep(0.02)
                    else: self.fail('expected PostgreSQL lock wait')
            self.assertEqual(future.result(timeout=12),'denied')
        group.refresh_from_db()
        self.assertEqual(group.status,'forming')
