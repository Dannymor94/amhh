"""Deny requests not arriving through the configured closed HTTPS proxy."""
from secrets import compare_digest
from django.conf import settings
from django.http import HttpResponseForbidden
from django.core.exceptions import DisallowedHost

class ProxyGate:
    def __init__(self,get_response):
        self.get_response=get_response
    def __call__(self,request):
        supplied=request.META.get('HTTP_X_AMHH_PROXY','')
        try:
            request.get_host()
            permitted=compare_digest(supplied.encode(),settings.DEMO_PROXY_TOKEN.encode()) and request.is_secure()
        except (DisallowedHost,UnicodeError):
            permitted=False
        if not permitted:
            return HttpResponseForbidden('Closed demo')
        response=self.get_response(request)
        response['Cache-Control']='no-store'
        response['X-Robots-Tag']='noindex, nofollow, noarchive'
        return response
