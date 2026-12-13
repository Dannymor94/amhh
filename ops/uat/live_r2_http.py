import http.cookiejar,json,sys,urllib.request,urllib.parse,urllib.error
from html.parser import HTMLParser
base='http://127.0.0.1:'+sys.argv[1]
creds=json.load(open(sys.argv[2],encoding='utf-8')); sc=json.load(open(sys.argv[3],encoding='utf-8'))
class Token(HTMLParser):
    value=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='input' and a.get('name')=='csrfmiddlewaretoken': self.value=a.get('value')
class LocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not newurl.startswith(base+'/'): raise RuntimeError('Unexpected redirect outside UAT')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch(opener,path,expected=200,data=None):
    if not path.startswith('/') or path.startswith('//'): raise RuntimeError('Invalid local path')
    req=urllib.request.Request(base+path,data=data,headers={'Referer':base+'/login/'})
    try:
        with opener.open(req,timeout=10) as res: status=res.status; body=res.read().decode('utf-8')
    except urllib.error.HTTPError as e: status=e.code; body=e.read().decode('utf-8')
    if status!=expected: raise SystemExit('HTTP smoke failed: '+path+' '+str(status))
    return body
for name,checks,denied in (
 ('demo_specialist', [('/subscriptions/','Мои интересы'),('/messages/','Сообщения'),(sc['early'],'data-unsaved-guard data-chat-composer method='),(sc['later'],'data-unsaved-guard data-chat-composer method='),(sc['resume'],'resume-position'),(sc['group'],'Занято мест'),('/community/',sc['idea_title'])], ['/operations/']),
 ('demo_teacher', [(sc['group'],'Минимум для старта'),('/community/',sc['idea_title'])], ['/operations/']),
 ('demo_employer', [(sc['early'],'data-unsaved-guard data-chat-composer method='),(sc['later'],'data-unsaved-guard data-chat-composer method=')], ['/operations/']),
 ('demo_admin', [('/operations/','')], [sc['early'],sc['later']])):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),LocalRedirect())
    parser=Token();parser.feed(fetch(opener,'/login/'))
    if not parser.value: raise SystemExit('Missing login CSRF token')
    fetch(opener,'/login/',data=urllib.parse.urlencode({'username':name,'password':creds['password'],'csrfmiddlewaretoken':parser.value}).encode())
    for path,marker in checks:
        if marker not in fetch(opener,path): raise SystemExit('Missing UAT marker: '+path)
    for path in denied: fetch(opener,path,expected=404)
print('UAT_HTTP_ROLE_SMOKE_PASS accounts=4')
