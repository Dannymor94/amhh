from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from .models import Profile,Member,ResumeDraft
from .resume import Project
from .privacy import export_section
from .privacy_minimize import schema

class ResumeTests(TransactionTestCase):
    def member(self,n):
        return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_resume_'+n))
    def test_draft_publish_and_scope(self):
        a,b=self.member('a'),self.member('b')
        p=Profile.objects.create(member=a,headline='Old public resume',discoverable=True,experience='Legacy experience')
        self.client.force_login(a.user)
        url='/me/resume/'
        self.assertContains(self.client.get(url),'Шаг 1 из 5')
        basic={'revision':0,'profile_revision':p.revision,'action':'next','headline':'New private draft','work_format':'hybrid','region':''}
        self.assertEqual(self.client.post(url,basic).status_code,400)
        self.assertFalse(ResumeDraft.objects.exists())
        basic['region']='Synthetic city'
        self.assertEqual(self.client.post(url,basic).url,url+'?step=2')
        p.refresh_from_db();self.assertEqual(p.headline,'Old public resume')
        self.assertContains(self.client.get(url),'Шаг 2 из 5')
        self.assertEqual(self.client.post(url+'?step=1',basic).status_code,409)
        self.client.force_login(b.user)
        self.assertNotContains(self.client.get(f'/profiles/{p.pk}/'),'New private draft')
        self.assertNotContains(self.client.get(url),'New private draft')
        self.client.force_login(a.user)
        payload={'revision':1,'profile_revision':p.revision,'action':'next','experience-TOTAL_FORMS':1,'experience-INITIAL_FORMS':0,'experience-0-company':'Synthetic firm','experience-0-position':'Engineer','experience-0-start':'2020-01','experience-0-current':'on'}
        self.assertEqual(self.client.post(url+'?step=2',payload).url,url+'?step=3')
        self.assertEqual(self.client.post(url+'?step=3',{'revision':2,'profile_revision':p.revision,'action':'next','education-TOTAL_FORMS':1,'education-INITIAL_FORMS':0}).url,url+'?step=4')
        self.assertEqual(self.client.post(url+'?step=4',{'revision':3,'profile_revision':p.revision,'action':'next','skills':'Python, SQL','projects-TOTAL_FORMS':1,'projects-INITIAL_FORMS':0,'projects-0-title':'Project','projects-0-url':'https://example.org/work'}).url,url+'?step=5')
        self.assertEqual(export_section(a.user_id,'resume_draft',0)['rows'][0]['data']['headline'],'New private draft')
        self.assertEqual(self.client.post(url+'?step=5',{'revision':4,'profile_revision':p.revision,'action':'publish','discoverable':'on'}).status_code,302)
        p.refresh_from_db()
        self.assertEqual(p.headline,'New private draft')
        self.assertEqual(p.experience,'Legacy experience')
        self.assertEqual(p.resume_experience[0]['company'],'Synthetic firm')
        self.assertEqual(p.resume_projects[0]['url'],'https://example.org/work')
        self.assertFalse(ResumeDraft.objects.exists())
        self.client.force_login(b.user)
        self.assertContains(self.client.get(f'/profiles/{p.pk}/'),'https://example.org/work')
        self.assertContains(self.client.get(f'/profiles/{p.pk}/'),'Legacy experience')
        schema()

    def test_url_csrf_and_stale_profile(self):
        for url in ('javascript:alert(1)','file:///etc/passwd','https://user:pass@example.org','data:text/html,test','https://example.org/\\abc'):
            self.assertFalse(Project({'title':'Test','url':url}).is_valid(),url)
        a=self.member('a')
        self.client.force_login(a.user)
        c=Client(enforce_csrf_checks=True);c.force_login(a.user)
        payload={'revision':0,'profile_revision':0,'headline':'Engineer','action':'next'}
        self.assertEqual(c.post('/me/resume/',payload).status_code,403)
        self.assertEqual(self.client.post('/me/resume/',payload).status_code,302)
        Profile.objects.create(member=a,headline='Concurrent')
        self.assertEqual(self.client.post('/me/resume/?step=5',{'revision':1,'profile_revision':0,'action':'publish'}).status_code,409)
        self.assertEqual(Profile.objects.get(member=a).headline,'Concurrent')
        self.assertEqual(self.client.post('/me/resume/discard/',{'revision':1}).status_code,302)
        self.assertFalse(ResumeDraft.objects.exists())

    def test_record_count_and_private_final_save(self):
        a=self.member('a')
        self.client.force_login(a.user)
        self.client.post('/me/resume/',{'revision':0,'profile_revision':0,'headline':'Draft','action':'next'})
        data={'revision':1,'profile_revision':0,'action':'add','experience-TOTAL_FORMS':1,'experience-INITIAL_FORMS':0,'experience-0-company':'Firm','experience-0-position':'Engineer','experience-0-start':'2020-01','experience-0-current':'on'}
        self.assertEqual(self.client.post('/me/resume/?step=2',data).status_code,302)
        self.assertEqual(self.client.post('/me/resume/?step=2',{'revision':2,'profile_revision':0,'action':'next','experience-TOTAL_FORMS':0,'experience-INITIAL_FORMS':0}).status_code,404)
        draft=ResumeDraft.objects.get(member=a)
        self.assertEqual(len(draft.data['resume_experience']),1)
        self.assertEqual(self.client.post('/me/resume/?step=5',{'revision':2,'profile_revision':0,'action':'save','discoverable':'on'}).status_code,302)
        self.assertFalse(Profile.objects.filter(member=a).exists())
        self.assertEqual(ResumeDraft.objects.get(member=a).step,5)


    def test_quick_resume_keeps_existing_sections_and_explicit_visibility(self):
        a,b=self.member('a'),self.member('b')
        p=Profile.objects.create(member=a,headline='Old headline',discoverable=False,experience='Legacy',resume_experience=[{'company':'Firm','position':'Engineer','start':'2020-01','end':'','current':True,'description':''}])
        self.client.force_login(a.user)
        url='/me/resume/'
        self.assertContains(self.client.get(url),'Сохранить и к предпросмотру')
        bad={'revision':0,'profile_revision':p.revision,'action':'preview','headline':'New headline','work_format':'hybrid','region':''}
        self.assertEqual(self.client.post(url,bad).status_code,400)
        self.assertFalse(ResumeDraft.objects.exists())
        response=self.client.post(url,bad|{'region':'Synthetic city'})
        self.assertEqual(response.url,url+'?step=5')
        p.refresh_from_db()
        self.assertEqual(p.headline,'Old headline')
        self.assertFalse(p.discoverable)
        self.assertEqual(self.client.post(url+'?step=5',{'revision':1,'profile_revision':p.revision,'action':'publish'}).status_code,302)
        p.refresh_from_db()
        self.assertEqual(p.headline,'New headline')
        self.assertEqual(p.resume_experience[0]['company'],'Firm')
        self.assertEqual(p.experience,'Legacy')
        self.assertFalse(p.discoverable)
        self.client.force_login(b.user)
        self.assertEqual(self.client.get(f'/profiles/{p.pk}/').status_code,404)

    def test_step_position_is_not_completion_percentage(self):
        a=self.member('position')
        self.client.force_login(a.user)
        url='/me/resume/'
        r=self.client.get(url)
        self.assertContains(r,'<div class="resume-position" aria-hidden="true"><span class="current"></span><span></span><span></span><span></span><span></span></div>')
        self.assertEqual(self.client.post(url,{'revision':0,'profile_revision':0,'headline':'Draft','action':'preview'}).status_code,302)
        r=self.client.get(url+'?step=5')
        self.assertContains(r,'Шаг 5 из 5')
        self.assertContains(r,'<div class="resume-position" aria-hidden="true"><span></span><span></span><span></span><span></span><span class="current"></span></div>')
        self.assertFalse(Profile.objects.filter(member=a).exists())
