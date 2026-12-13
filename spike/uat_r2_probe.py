"""Verify the exact installer fixture and HTTP smoke on isolated synthetic PostgreSQL."""
import json
import runpy
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from django.conf import settings
from django.test import LiveServerTestCase,override_settings
from .demo_seed import seed
from .models import Member,LearningGroup,GroupInterest,Initiative,ResumeDraft,Application,Agreement
from .worker import run_tick
from . import resume

HELPERS=Path(__file__).resolve().parents[1]/'ops'/'uat'

@override_settings(MIDDLEWARE=[settings.MIDDLEWARE[0],'spike.request_budget.BodyLimit',
    'spike.role_barrier.RoleBarrier',*settings.MIDDLEWARE[1:],'spike.request_budget.RequestBudget'],
    DEMO_ROLE_CHOOSER=True,SESSION_COOKIE_NAME='amhh_uat_9749641_r2_session',
    CSRF_COOKIE_NAME='amhh_uat_9749641_r2_csrf')
class UatR2Probe(LiveServerTestCase):
    host='127.0.0.1'
    def exercise(self,preserve):
        creds=seed()
        specialist=Member.objects.get(user__username='demo_specialist')
        if preserve:
            state=resume.load(specialist.pk)
            result=resume.save_step(specialist.pk,1,0,state['profile_revision'],
                {'headline':'Existing synthetic draft','work_format':'remote'},'next')[-1]
            self.assertEqual(result,'2')
        old=ResumeDraft.objects.filter(member=specialist).values().first()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); credentials=p/'credentials.json'; scenarios=p/'scenarios.json'
            credentials.write_text(json.dumps(creds),encoding='utf-8')
            with patch.object(sys,'argv',[str(HELPERS/'live_r2_scenarios.py'),str(credentials),str(scenarios),'abcdef0123456789']):
                runpy.run_path(str(HELPERS/'live_r2_scenarios.py'),run_name='__main__')
            sc=json.loads(scenarios.read_text(encoding='utf-8'))
            group=LearningGroup.objects.get(title=sc['group_title'])
            self.assertEqual(GroupInterest.objects.filter(group=group,state='enrolled',member__active=True).count(),4)
            self.assertEqual(group.minimum,5)
            self.assertEqual(Initiative.objects.get(title=sc['idea_title']).status,'open')
            self.assertEqual(Application.objects.get(pk=int(sc['early'].split('/')[2])).status,'pending')
            self.assertEqual(Agreement.objects.get(pk=int(sc['later'].split('/')[2])).status,'active')
            if preserve:
                self.assertEqual(ResumeDraft.objects.filter(member=specialist).values().first(),old)
            else:
                self.assertEqual(ResumeDraft.objects.get(member=specialist).step,2)
            self.assertEqual(run_tick()['errors'],0)
            with patch.object(sys,'argv',[str(HELPERS/'live_r2_http.py'),str(urlsplit(self.live_server_url).port),str(credentials),str(scenarios)]):
                runpy.run_path(str(HELPERS/'live_r2_http.py'),run_name='__main__')
        print('UAT_R2_HELPERS_PASS preserve='+str(preserve),flush=True)
    def test_fresh(self):
        self.exercise(False)
    def test_existing_draft_preserved(self):
        self.exercise(True)
