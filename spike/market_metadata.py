"""Explicit RUB metadata; never infer amounts from legacy free text."""
from django.db.models import Q
MODES={'unspecified':'Не указано','negotiable':'По договорённости','free':'Без оплаты','range':'Сумма или диапазон'}
UNITS={'unspecified':'Не указано','hour':'за час','month':'за месяц','project':'за проект','session':'за занятие','course':'за курс'}
KEYS=('region','pay_mode','pay_unit','pay_min','pay_max')
DEFAULTS={'region':'','pay_mode':'unspecified','pay_unit':'unspecified','pay_min':0,'pay_max':0}
MAX_AMOUNT=100000000

def amount(v):
    if v is None or v=='': return 0
    if isinstance(v,str) and v.isascii() and v.isdecimal() and len(v)<=9: v=int(v)
    if type(v) is not int or not 0<=v<=MAX_AMOUNT: raise ValueError('invalid amount')
    return v

def metadata(data,search=False):
    region=data.get('region','')
    mode=data.get('pay_mode') or 'unspecified'
    unit=data.get('pay_unit') or 'unspecified'
    low,high=amount(data.get('pay_min')),amount(data.get('pay_max'))
    if not isinstance(region,str) or len(region)>120 or mode not in MODES or unit not in UNITS: raise ValueError('invalid metadata')
    region=' '.join(region.split())
    if search:
        if mode!='range' and (low or high or unit!='unspecified'): raise ValueError('choose numeric compensation')
        if mode=='range' and (unit=='unspecified' or (high and low>high)): raise ValueError('choose comparable unit and bounds')
    elif mode=='range':
        if unit=='unspecified' or not low or high<low: raise ValueError('invalid compensation range')
    elif low or high or unit!='unspecified': raise ValueError('numeric values require range')
    return dict(region=region,pay_mode=mode,pay_unit=unit,pay_min=low,pay_max=high)

def filter_listings(qs,data):
    if data['region']: qs=qs.filter(region__iexact=data['region'])
    if data['pay_mode']!='unspecified': qs=qs.filter(pay_mode=data['pay_mode'])
    if data['pay_mode']=='range':
        qs=qs.filter(pay_unit=data['pay_unit'])
        if data['pay_min']: qs=qs.filter(pay_max__gte=data['pay_min'])
        if data['pay_max']: qs=qs.filter(pay_min__lte=data['pay_max'])
    return qs

def label(row):
    mode=row.get('pay_mode','unspecified')
    if mode=='range':
        low,high=row['pay_min'],row['pay_max']
        price=f'{low:,}'.replace(',',' ') if low==high else f'{low:,}–{high:,}'.replace(',',' ')
        return f"{price} ₽ {UNITS[row['pay_unit']]}"
    return MODES.get(mode,'') if mode!='unspecified' else ''
