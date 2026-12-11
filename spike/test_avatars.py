from base64 import urlsafe_b64encode,b64decode
from urllib.parse import urlencode
import struct,zlib
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from .models import Avatar,Member,Profile,ContactBlock
from .avatars import change,encode_pixels,RAW_SIZE,SIZE
from .services import Rejected
from .privacy import export_section
from .privacy_minimize import schema

class AvatarTests(TransactionTestCase):
    def setUp(self):
        def member(n): return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_avatar_'+n))
        self.a,self.b=member('a'),member('b')
        self.p=Profile.objects.create(member=self.a,headline='Candidate',employer_name='Company',discoverable=False,employer_discoverable=True)
        self.pixels=urlsafe_b64encode(bytes([13,42,99])*(SIZE*SIZE)).decode()
    def test_fixed_png_and_rejected_payload(self):
        data=encode_pixels(self.pixels)
        self.assertEqual(data[:8],b'\x89PNG\r\n\x1a\n')
        offset=8;kinds=[]
        while offset<len(data):
            size=struct.unpack('>I',data[offset:offset+4])[0];kind=data[offset+4:offset+8];body=data[offset+8:offset+8+size]
            self.assertEqual(zlib.crc32(kind+body)&0xffffffff,struct.unpack('>I',data[offset+8+size:offset+12+size])[0])
            kinds.append(kind)
            if kind==b'IHDR': self.assertEqual(struct.unpack('>IIBBBBB',body),(120,120,8,2,0,0,0))
            if kind==b'IDAT': self.assertEqual(zlib.decompress(body),(b'\x00'+bytes([13,42,99])*SIZE)*SIZE)
            offset+=size+12
        self.assertEqual(kinds,[b'IHDR',b'IDAT',b'IEND'])
        for value in ('<svg/>',self.pixels+'a',self.pixels[:-1],self.pixels[:-1]+'=', '!'*len(self.pixels)):
            with self.assertRaises(Rejected): encode_pixels(value)
    def test_visibility_export_replace_delete(self):
        for kind in ('person','company'): change(self.a.pk,kind,'','save',self.pixels)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/me/professional/'),'Моя фотография')
        self.assertEqual(self.client.get('/me/avatar/person/image/').status_code,200)
        c=Client(enforce_csrf_checks=True);c.force_login(self.a.user)
        self.assertEqual(c.post('/me/avatar/person/',{'action':'delete','version':''}).status_code,403)
        self.client.force_login(self.b.user)
        person=f'/avatars/{self.p.pk}/person/';company=f'/avatars/{self.p.pk}/company/'
        self.assertEqual(self.client.get(person).status_code,404)
        response=self.client.get(company)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'image/png')
        self.assertIn('no-store',response['Cache-Control'])
        self.p.discoverable=True;self.p.save(update_fields=['discoverable'])
        self.assertEqual(self.client.get(person).status_code,200)
        ContactBlock.objects.create(owner=self.a,target=self.b)
        self.assertEqual(self.client.get(person).status_code,404)
        self.assertEqual(self.client.get(company).status_code,404)
        ContactBlock.objects.all().delete()
        self.p.moderation_hidden=True;self.p.save(update_fields=['moderation_hidden'])
        self.assertEqual(self.client.get(person).status_code,404)
        self.assertEqual(self.client.get(company).status_code,404)
        self.assertEqual(export_section(self.b.user_id,'avatars',0)['rows'],[])
        own=export_section(self.a.user_id,'avatars',0)['rows']
        self.assertEqual(len(own),2)
        self.assertEqual(b64decode(own[0]['png']),encode_pixels(self.pixels))
        self.assertNotIn('version',own[0])
        old=Avatar.objects.get(member=self.a,kind='person').version
        change(self.a.pk,'person',str(old),'save',self.pixels)
        with self.assertRaises(Rejected): change(self.a.pk,'person',str(old),'delete')
        self.client.force_login(self.a.user)
        row=Avatar.objects.get(member=self.a,kind='person')
        self.assertEqual(self.client.post('/me/avatar/person/',urlencode({'action':'delete','version':str(row.version)}),content_type='application/x-www-form-urlencoded').status_code,302)
        self.assertEqual(self.client.get('/me/avatar/person/image/').status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(company).status_code,404)
        schema()

    def test_release_body_gate_and_http_rejection(self):
        from django.test import RequestFactory
        from django.http import HttpResponse
        from .request_budget import BodyLimit
        gate=BodyLimit(lambda request:HttpResponse('ok'))
        factory=RequestFactory()
        body=urlencode({'action':'save','version':'','pixels':self.pixels})
        self.assertEqual(gate(factory.post('/me/avatar/person/',body,content_type='application/x-www-form-urlencoded')).status_code,200)
        self.assertEqual(gate(factory.post('/me/avatar/person/',body+'x'*10000,content_type='application/x-www-form-urlencoded')).status_code,413)
        self.assertEqual(gate(factory.post('/me/avatar/person/',{'pixels':self.pixels})).status_code,415)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.post('/me/avatar/person/',urlencode({'action':'save','version':'','pixels':'<svg/>'}),content_type='application/x-www-form-urlencoded').status_code,400)
        self.assertFalse(Avatar.objects.exists())

    def test_http_upload_and_public_surfaces(self):
        from .account import publish
        from .services import apply,accept
        self.client.force_login(self.a.user)
        body=urlencode({'action':'save','version':'','pixels':self.pixels})
        self.assertLess(len(body),65536)
        self.assertEqual(self.client.post('/me/avatar/person/',body,content_type='application/x-www-form-urlencoded').status_code,302)
        change(self.a.pk,'company','','save',self.pixels)
        self.p.discoverable=True;self.p.save(update_fields=['discoverable'])
        l=publish(self.a.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1,'company_name':'Company'})
        app=apply(l.pk,self.b.pk)
        person=f'/avatars/{self.p.pk}/person/';company=f'/avatars/{self.p.pk}/company/'
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get(f'/profiles/{self.p.pk}/'),person)
        self.assertContains(self.client.get(f'/companies/{self.p.pk}/'),company)
        self.assertContains(self.client.get(f'/listings/{l.pk}/'),company)
        self.assertContains(self.client.get('/?kind=people'),person)
        self.assertContains(self.client.get(f'/applications/{app.pk}/conversation/'),person)
        agreement=accept(app.pk,self.a.pk)
        self.assertContains(self.client.get(f'/agreements/{agreement.pk}/thread/'),person)
        self.p.discoverable=False;self.p.save(update_fields=['discoverable'])
        self.assertNotContains(self.client.get(f'/agreements/{agreement.pk}/thread/'),person)
        self.a.active=False;self.a.save(update_fields=['active'])
        self.assertEqual(self.client.get(company).status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(person).status_code,404)

    def test_incoming_identity_projection_respects_visibility_and_blocks(self):
        from .account import publish
        from .services import apply
        self.p.display_name='Synthetic visible applicant'
        self.p.discoverable=True
        self.p.save(update_fields=['display_name','discoverable'])
        change(self.a.pk,'person','','save',self.pixels)
        listing=publish(self.b.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        apply(listing.pk,self.a.pk)
        self.client.force_login(self.b.user)
        url='/me/replies/'
        photo=f'/avatars/{self.p.pk}/person/'
        response=self.client.get(url)
        self.assertContains(response,'Synthetic visible applicant')
        self.assertContains(response,photo)
        self.assertNotContains(response,f'Участник №{self.a.pk}')
        ContactBlock.objects.create(owner=self.a,target=self.b)
        response=self.client.get(url)
        self.assertNotContains(response,'Synthetic visible applicant')
        self.assertNotContains(response,photo)
        self.assertContains(response,'Участник · профиль недоступен')
        ContactBlock.objects.all().delete()
        self.p.discoverable=False;self.p.save(update_fields=['discoverable'])
        self.assertNotContains(self.client.get(url),'Synthetic visible applicant')
