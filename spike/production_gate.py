"""Production perimeter draft; does not activate or replace membership checks."""
from secrets import compare_digest
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponseForbidden

class ProductionProxyGate:
    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        try:
            token=request.META.get('HTTP_X_AMHH_PROXY','')
            scheme=request.META.get('HTTP_X_FORWARDED_PROTO','')
            permitted=(isinstance(token,str)
                and compare_digest(token.encode(),settings.PRODUCTION_PROXY_TOKEN.encode())
                and scheme=='https' and request.is_secure()
                and 'https://'+request.get_host()==settings.PRODUCTION_ORIGIN)
        except (DisallowedHost,UnicodeError,TypeError):
            permitted=False
        if permitted:
            response=self.get_response(request)
        else:
            response=HttpResponseForbidden('Недоступно')
        response['Cache-Control']='no-store'
        response['X-Robots-Tag']='noindex, nofollow, noarchive'
        return response
