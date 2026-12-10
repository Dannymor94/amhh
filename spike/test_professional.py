from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from .models import Member,Profile,Listing,Review
from .account import publish
from .services import apply,accept,confirm
from .conversations import review
from .professional import public_ratings

class ProfessionalTests(TransactionTestCase):
    def member(self,n):
        return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_prof_'+str(n)))

    def test_reputation_consent_role_threshold_and_revocation(self):
        owner=self.member(1)
        p=Profile.objects.create(member=owner,headline='Employer',discoverable=True,reputation_opt_in=True)
        listing=publish(owner.pk,{'kind':'work','intent':'hire','title':'Vacancy','description':'Terms','capacity':4})
        reviewers=[self.member(n) for n in range(2,6)]
        agreements=[]
        for i,member in enumerate(reviewers):
            agreement=accept(apply(listing.pk,member.pk).pk,owner.pk)
            confirm(agreement.pk,owner.pk,1,'hired');confirm(agreement.pk,member.pk,1,'started')
            review(agreement.pk,member.pk,5-i%2,'PRIVATE-TEXT',aggregate_consent=i<3)
            if i!=2: review(agreement.pk,owner.pk,5,'PRIVATE-RECIPROCAL')
            agreements.append(agreement)
        self.assertEqual(public_ratings({owner.pk}),{})
        review(agreements[2].pk,owner.pk,5,'PRIVATE-RECIPROCAL')
        rating=public_ratings({owner.pk})[owner.pk]['employer']
        self.assertEqual(rating['count'],3)
        self.client.force_login(reviewers[3].user)
        response=self.client.get(f'/profiles/{p.pk}/')
        self.assertContains(response,'Оценок: 3')
        self.assertNotContains(response,'PRIVATE-TEXT')
        self.assertContains(self.client.get(f'/listings/{listing.pk}/'),'Оценок: 3')
        self.assertEqual(self.client.post(f'/agreements/{agreements[0].pk}/review/visibility/',{'consent':'withdraw'}).status_code,404)
        self.client.force_login(reviewers[0].user)
        url=f'/agreements/{agreements[0].pk}/review/visibility/'
        c=Client(enforce_csrf_checks=True);c.force_login(reviewers[0].user)
        self.assertEqual(c.post(url,{'consent':'withdraw'}).status_code,403)
        self.assertEqual(self.client.post(url,{'consent':'withdraw'}).status_code,302)
        self.assertEqual(public_ratings({owner.pk}),{})
        self.assertEqual(self.client.post(url,{'consent':'allow'}).status_code,302)
        self.assertEqual(public_ratings({owner.pk})[owner.pk]['employer']['count'],3)
        p.reputation_opt_in=False;p.save(update_fields=['reputation_opt_in'])
        self.assertEqual(public_ratings({owner.pk}),{})
        p.reputation_opt_in=True;p.save(update_fields=['reputation_opt_in'])
        reviewers[1].active=False;reviewers[1].save(update_fields=['active'])
        self.assertEqual(public_ratings({owner.pk}),{})
        self.assertFalse(Review.objects.get(agreement=agreements[3],author=reviewers[3]).aggregate_consent)

    def test_company_visibility_and_owner_binding(self):
        a,b,c=self.member(1),self.member(2),self.member(3)
        self.client.force_login(a.user)
        self.assertContains(self.client.get('/me/company/'),'Название компании')
        response=self.client.post('/me/company/',{'revision':0,'employer_name':'Synthetic firm','employer_about':'Public description','discoverable':'on'})
        self.assertEqual(response.status_code,302)
        p=Profile.objects.get(member=a)
        url=f'/companies/{p.pk}/'
        self.assertEqual(response.url,url)
        self.assertEqual(self.client.post('/me/company/',{'revision':0,'employer_name':'Stale'}).status_code,409)
        l=publish(a.pk,{'kind':'work','intent':'hire','title':'Own vacancy','description':'Terms','capacity':1,'company_name':'Synthetic firm'})
        other=publish(c.pk,{'kind':'work','intent':'hire','title':'Other vacancy','description':'Terms','capacity':1,'company_name':'Synthetic firm'})
        self.client.force_login(b.user)
        self.assertContains(self.client.get(url),'Own vacancy')
        self.assertNotContains(self.client.get(url),'Other vacancy')
        self.assertContains(self.client.get(f'/listings/{l.pk}/'),url)
        self.assertNotContains(self.client.get(f'/listings/{other.pk}/'),url)
        p.moderation_hidden=True;p.save(update_fields=['moderation_hidden'])
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertNotContains(self.client.get(f'/listings/{l.pk}/'),url)
        self.client.force_login(a.user)
        self.assertContains(self.client.get(url),'Карточка скрыта')
        self.assertContains(self.client.get('/listings/new/?intent=hire'),'value="Synthetic firm"')
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,404)

    def test_company_visibility_independent_and_rename(self):
        a,b=self.member(1),self.member(2)
        from .professional import save_employer_card
        p=save_employer_card(a.pk,{'revision':0,'employer_name':'Old name','employer_about':'Company public','discoverable':True})
        self.assertFalse(p.discoverable)
        p.summary='PRIVATE-RESUME';p.region='PRIVATE-REGION';p.save()
        listing=publish(a.pk,{'kind':'work','intent':'hire','title':'Own vacancy','description':'Terms','capacity':1,'company_name':'Old name'})
        self.assertTrue(listing.employer_linked)
        p=save_employer_card(a.pk,{'revision':p.revision,'employer_name':'New name','employer_about':'Company public','discoverable':True})
        listing.refresh_from_db()
        self.assertEqual(listing.company_name,'Old name')
        self.assertEqual(listing.content_revision,0)
        self.client.force_login(b.user)
        url=f'/companies/{p.pk}/'
        self.assertContains(self.client.get(url),'Own vacancy')
        self.assertNotContains(self.client.get(url),'PRIVATE-REGION')
        self.assertNotContains(self.client.get(url),'PRIVATE-RESUME')
        self.assertEqual(self.client.get(f'/profiles/{p.pk}/').status_code,404)
        self.assertContains(self.client.get(f'/listings/{listing.pk}/'),url)
        self.assertContains(self.client.get(f'/listings/{listing.pk}/'),'Текущее название: New name')
        from .moderation import report,inspect
        admin=self.member(3);admin.role='central_admin';admin.save(update_fields=['role'])
        item=report(b.pk,'profile',p.pk,'Company report')
        item.ticket.assignee=admin;item.ticket.save(update_fields=['assignee'])
        view=inspect(admin.pk,item.pk)
        self.assertEqual(view['employer_about'],'Company public')
        self.assertEqual(view['description'],'')
        self.assertEqual(view['professional_fields'],[])
        p=save_employer_card(a.pk,{'revision':p.revision,'employer_name':'New name','employer_about':'Company public','discoverable':False})
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertNotContains(self.client.get(f'/listings/{listing.pk}/'),url)
