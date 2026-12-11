"""Bounded RGB-to-PNG encoding. No arbitrary image decoder or file storage."""
import base64,binascii,struct,zlib,re
from uuid import uuid4
from django.db import transaction
from django.db.models import Q,Exists,OuterRef
from .models import Avatar,Profile,ContactBlock
from .services import Rejected,lock_members

SIZE=120
RAW_SIZE=SIZE*SIZE*3
ENCODED_SIZE=RAW_SIZE//3*4
KINDS={'person','company'}
def check_kind(kind):
    if kind not in KINDS: raise Rejected('invalid avatar kind')

def chunk(kind,data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)

def encode_pixels(value):
    # Fixed dimensions and byte count; no user-controlled compression, file
    # headers, metadata, ICC, EXIF, animation or paths ever enter the decoder.
    if not isinstance(value,str) or len(value)!=ENCODED_SIZE or not re.fullmatch(r'[A-Za-z0-9_-]+',value):
        raise Rejected('invalid pixels')
    try: raw=base64.b64decode(value,altchars=b'-_',validate=True)
    except (ValueError,binascii.Error): raise Rejected('invalid pixels')
    if len(raw)!=RAW_SIZE: raise Rejected('invalid pixels')
    stride=SIZE*3
    scanlines=b''.join(b'\x00'+raw[i:i+stride] for i in range(0,RAW_SIZE,stride))
    result=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',SIZE,SIZE,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(scanlines,6))+chunk(b'IEND',b'')
    if len(result)>45000: raise Rejected('avatar size')
    return result

@transaction.atomic
def initial(actor,kind):
    check_kind(kind);lock_members(actor)
    if kind=='company' and not Profile.objects.filter(member_id=actor).exclude(employer_name='').exists(): raise Rejected('company required')
    row=Avatar.objects.filter(member_id=actor,kind=kind).values('version','updated_at').first()
    return row

@transaction.atomic
def change(actor,kind,expected,action,pixels=''):
    check_kind(kind);lock_members(actor)
    if kind=='company' and not Profile.objects.filter(member_id=actor).exclude(employer_name='').exists(): raise Rejected('company required')
    row=Avatar.objects.select_for_update().filter(member_id=actor,kind=kind).defer('png').first()
    if not isinstance(expected,str) or expected!=(str(row.version) if row else ''): raise Rejected('stale avatar')
    if action=='delete':
        if row: row.delete()
    elif action=='save':
        png=encode_pixels(pixels)
        if row:
            row.png=png;row.version=uuid4();row.save(update_fields=['png','version','updated_at'])
        else: Avatar.objects.create(member_id=actor,kind=kind,png=png,version=uuid4())
    else: raise Rejected('invalid avatar action')

def visible_profiles(actor,kind):
    check_kind(kind)
    blocked=ContactBlock.objects.filter(Q(owner_id=actor,target_id=OuterRef('member_id'))|Q(target_id=actor,owner_id=OuterRef('member_id')))
    visibility=Q(discoverable=True) if kind=='person' else Q(employer_discoverable=True)&~Q(employer_name='')
    return Profile.objects.filter(member__active=True).filter(Q(member_id=actor)| (visibility&Q(moderation_hidden=False)&~Exists(blocked)))

def public_ids(actor,profile_ids,kind):
    if not profile_ids: return set()
    matching=Avatar.objects.filter(member_id=OuterRef('member_id'),kind=kind)
    return set(visible_profiles(actor,kind).filter(pk__in=profile_ids).filter(Exists(matching)).values_list('pk',flat=True))

def for_member(actor,member):
    matching=Avatar.objects.filter(member_id=OuterRef('member_id'),kind='person')
    return visible_profiles(actor,'person').filter(member_id=member).filter(Exists(matching)).values_list('pk',flat=True).first()

@transaction.atomic
def read(actor,kind,pk=None):
    check_kind(kind);lock_members(actor)
    if pk is None: member=actor
    else:
        member=visible_profiles(actor,kind).filter(pk=pk).values_list('member_id',flat=True).first()
        if member is None: raise Rejected('not found')
    # Repeat all visibility predicates in the same SQL statement that reads pixels.
    rows=Avatar.objects.filter(member_id=member,kind=kind)
    if pk is not None: rows=rows.filter(member_id__in=visible_profiles(actor,kind).filter(pk=pk).values('member_id'))
    value=rows.values_list('png',flat=True).first()
    if value is None: raise Rejected('not found')
    return bytes(value)


def participant_identities(actor,member_ids):
    """Bounded identity projection for already-authorized participant rows."""
    if not member_ids: return {}
    rows=list(visible_profiles(actor,'person').filter(member_id__in=member_ids).values('id','member_id','headline','display_name'))
    photos=public_ids(actor,{row['id'] for row in rows},'person')
    for row in rows:
        row['avatar_id']=row['id'] if row['id'] in photos else None
    return {row['member_id']:row for row in rows}
