from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from .models import Member,Profile,Listing,Application,CandidateInvitation,Agreement,Notification
from .account import publish
from .services import Rejected,accept
from .recruitment import invite,decide,set_stage
from .privacy_minimize import schema

class RecruitmentTests(TransactionTestCase):
    def setUp(self):
        def member(n): return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_recruit_'+n))
        self.owner,self.candidate,self.other=map(member,['owner','candidate','other'])
        self.profile=Profile.objects.create(member=self.candidate,headline='Candidate',discoverable=True,contact_opt_in=True)
        self.listing=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Vacancy','description':'Terms','capacity':1})
    def test_candidate_choice_and_owner_stage(self):
        self.client.force_login(self.owner.user)
        url=f'/profiles/{self.profile.pk}/invite/'
        self.assertContains(self.client.get(f'/profiles/{self.profile.pk}/'),'Пригласить на вакансию')
        self.assertContains(self.client.get(url),'Vacancy')
        self.assertEqual(self.client.post(url,{'vacancy':f'{self.listing.pk}:0'}).status_code,302)
        item=CandidateInvitation.objects.get()
        self.assertEqual(invite(self.owner.pk,self.profile.pk,self.listing.pk,0).pk,item.pk)
        self.assertFalse(Application.objects.exists())
        self.assertFalse(Agreement.objects.exists())
        self.assertEqual(Notification.objects.filter(kind='candidate_invite').count(),1)
        self.client.force_login(self.other.user)
        self.assertNotContains(self.client.get('/me/hiring-invitations/'),'Vacancy')
        self.assertEqual(self.client.post(f'/hiring-invitations/{item.pk}/decision/',{'action':'accept'}).status_code,404)
        self.client.force_login(self.candidate.user)
        self.assertContains(self.client.get('/me/hiring-invitations/'),'Vacancy')
        self.assertEqual(self.client.post(f'/hiring-invitations/{item.pk}/decision/',{'action':'accept'}).status_code,302)
        app=Application.objects.get()
        self.assertEqual(app.member_id,self.candidate.pk)
        self.assertFalse(Agreement.objects.exists())
        self.assertEqual(self.client.post(f'/applications/{app.pk}/hiring-stage/',{'expected':'new','stage':'interview','content_revision':0}).status_code,404)
        self.client.force_login(self.owner.user)
        dest=f'/me/?domain=work&vacancy={self.listing.pk}'
        self.assertContains(self.client.get(dest),'Подбор кандидатов')
        self.assertEqual(self.client.post(f'/applications/{app.pk}/hiring-stage/',{'expected':'new','stage':'interview','content_revision':0}).url,dest+'#incoming')
        app.refresh_from_db()
        self.assertEqual(app.hiring_stage,'interview')
        with self.assertRaises(Rejected): set_stage(self.owner.pk,app.pk,'new','screening',0)
        agreement=accept(app.pk,self.owner.pk)
        self.assertEqual(agreement.status,'active')
        with self.assertRaises(Rejected): set_stage(self.owner.pk,app.pk,'interview','screening',0)
        schema()
    def test_consent_revision_and_csrf(self):
        self.profile.contact_opt_in=False;self.profile.save(update_fields=['contact_opt_in'])
        with self.assertRaises(Rejected): invite(self.owner.pk,self.profile.pk,self.listing.pk,0)
        self.profile.contact_opt_in=True;self.profile.save(update_fields=['contact_opt_in'])
        with self.assertRaises(Rejected): invite(self.other.pk,self.profile.pk,self.listing.pk,0)
        c=Client(enforce_csrf_checks=True);c.force_login(self.owner.user)
        self.assertEqual(c.post(f'/profiles/{self.profile.pk}/invite/',{'vacancy':f'{self.listing.pk}:0'}).status_code,403)
        item=invite(self.owner.pk,self.profile.pk,self.listing.pk,0)
        Listing.objects.filter(pk=self.listing.pk).update(content_revision=1)
        with self.assertRaises(Rejected): decide(self.candidate.pk,item.pk,'accept')
        self.assertFalse(Application.objects.exists())
        self.assertEqual(decide(self.candidate.pk,item.pk,'decline').status,'declined')
        with self.assertRaises(Rejected): decide(self.candidate.pk,item.pk,'accept')

    def test_existing_closed_reply_disables_invitation_acceptance(self):
        from .services import apply,decide_application
        item=invite(self.owner.pk,self.profile.pk,self.listing.pk,0)
        app=apply(self.listing.pk,self.candidate.pk)
        decide_application(app.pk,self.candidate.pk,'withdraw')
        self.client.force_login(self.candidate.user)
        response=self.client.get('/me/hiring-invitations/')
        self.assertContains(response,'Приглашение больше недоступно')
        self.assertNotContains(response,'name="action" value="accept"')
        with self.assertRaises(Rejected): decide(self.candidate.pk,item.pk,'accept')
        self.assertEqual(Application.objects.count(),1)
        self.assertFalse(Agreement.objects.exists())
