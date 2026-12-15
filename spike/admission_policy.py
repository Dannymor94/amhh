"""Versioned registration evidence. Does not determine legal basis or authorize launch.

A deployment may exercise synthetic policy documents. Real content must be
approved and retained externally; never infer legal consent from these flags.
"""
import hashlib,json,re
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

def current():
    bundle=getattr(settings,'MVP_ADMISSION_POLICY',None)
    required=getattr(settings,'MVP_ADMISSION_REQUIRED',False)
    if bundle is None and not required: return None
    return validate_bundle(bundle)

def validate_bundle(bundle):
    if not isinstance(bundle,dict) or set(bundle)!={'version','rules','privacy_notice','age_policy'}:
        raise ImproperlyConfigured('approved admission documents missing')
    version=bundle['version']
    if not isinstance(version,str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,64}',version):
        raise ImproperlyConfigured('invalid admission document version')
    for key in ('rules','privacy_notice'):
        if not isinstance(bundle[key],str) or not 1<=len(bundle[key].strip())<=20000 or len(bundle[key])>20000:
            raise ImproperlyConfigured('invalid admission document text')
    # First candidate supports only the proposed adult pilot. This is not
    # identity/age verification; operator admission policy must be approved.
    if bundle['age_policy']!='adult-only':
        raise ImproperlyConfigured('unsupported admission age policy')
    digest=hashlib.sha256(json.dumps(bundle,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    return {**bundle,'digest':digest}

def evidence(bundle,digest=None,rules=False,notice=False,adult=False):
    from .services import Rejected
    if bundle is None: return {}
    if digest!=bundle['digest'] or rules is not True or notice is not True or adult is not True:
        raise Rejected('admission document acknowledgement required')
    return {'admission_version':bundle['version'],'admission_digest':bundle['digest'],'adult_declared':True}
