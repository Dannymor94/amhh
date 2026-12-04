from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member, Listing, Profile, Message, Notification
from .services import apply, accept

class FinalPagingTests(TransactionTestCase):
    def setUp(self):
        User=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,user=User.objects.create_user(username='synthetic_page_a'))
        self.b=Member.objects.create(active=True,unit=2,user=User.objects.create_user(username='synthetic_page_b'))
        self.c=Member.objects.create(active=True,unit=3,user=User.objects.create_user(username='synthetic_page_c'))
        self.client.force_login(self.a.user)

    def test_search_pages_preserve_filters_and_profile_scope(self):
        now=timezone.now()
        items=[Listing(owner=self.b,kind='work',intent='hire',title=f'Python synthetic {n}',expires_at=now+timedelta(days=1)) for n in range(31)]
        Listing.objects.bulk_create(items)
        Listing.objects.create(owner=self.b,kind='learning',intent='teach',title='Python synthetic learning',expires_at=now+timedelta(days=1))
        first=self.client.get('/',{'kind':'work','q':'Python','side':'offer'})
        second=self.client.get('/',{'kind':'work','q':'Python','side':'offer','listing_page':2})
        self.assertEqual(len(first.context['listings']),30)
        self.assertEqual([x['id'] for x in second.context['listings']],[items[0].pk])
        self.assertContains(first,'listing_page=2')
        self.assertNotContains(second,'Python synthetic learning')
        people=[Member.objects.create(active=True,unit=2) for _ in range(31)]
        Profile.objects.bulk_create([Profile(member=p,headline='Visible Python',discoverable=True) for p in people])
        Profile.objects.create(member=self.c,headline='PRIVATE-PAGE',discoverable=False)
        response=self.client.get('/',{'kind':'people','profile_page':2})
        self.assertEqual(len(response.context['profiles']),1)
        self.assertNotContains(response,'PRIVATE-PAGE')
        self.assertEqual(self.client.get('/',{'kind':'people','profile_page':'bad'}).context['profile_pager']['number'],1)

    def test_inbox_and_thread_pages_never_include_outsiders(self):
        mine=[Notification(member=self.a,kind='listing_due',object_id=1,key=f'mine-{n}') for n in range(51)]
        Notification.objects.bulk_create(mine)
        outsider=Notification.objects.create(member=self.c,kind='listing_due',object_id=1,key='outsider')
        response=self.client.get('/inbox/',{'page':2})
        self.assertEqual([x['id'] for x in response.context['rows']],[mine[0].pk])
        self.assertEqual(self.client.post(f'/inbox/{outsider.pk}/read/',{'page':2}).status_code,404)
        self.assertRedirects(self.client.post(f'/inbox/{mine[0].pk}/read/',{'page':2}),'/inbox/?page=2')
        listing=Listing.objects.create(owner=self.b,expires_at=timezone.now()+timedelta(days=1))
        agreement=accept(apply(listing.pk,self.a.pk).pk,self.b.pk)
        Message.objects.bulk_create([Message(agreement=agreement,sender=self.b,nonce=uuid4(),body=f'History {n}') for n in range(101)])
        url=f'/agreements/{agreement.pk}/thread/'
        first=self.client.get(url)
        older=self.client.get(url,{'page':2})
        self.assertEqual(len(first.context['messages']),100)
        self.assertEqual([m['body'] for m in older.context['messages']],['History 0'])
        self.assertContains(first,'page=2')
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.get(url,{'page':2}).status_code,404)
