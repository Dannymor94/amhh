"""Best-effort, private acknowledgments of completed UI operations.

Not an audit log or proof of current state. A concurrent tab may consume or
replace a receipt. Session persistence is outside the RC2 role transaction.
No personal content or object identifiers; fixed codes and actor binding only.
"""
import time

KEY='ui_operation_receipts'
TTL=120
MESSAGES={
    'interests':{
        'saved':'Уведомления по выбранным интересам включены.',
        'removed':'Интерес удалён. Новые уведомления по нему не будут создаваться, если нет другого совпадающего интереса.',
    },
    'saved_market':{
        'favorite_add':'Объявление сохранено в избранном.',
        'favorite_remove':'Объявление убрано из избранного.',
        'search_save':'Поиск сохранён.',
        'search_remove':'Поиск удалён.',
    },
    'profile_home':{
        'draft_saved':'Черновик резюме сохранён. Другие участники его не видят.',
        'resume_updated':'Резюме обновлено. Текущая видимость указана в профиле.',
    },
}

def _valid(row, destination, actor, now):
    return (isinstance(row,list) and len(row)==3 and type(row[0]) is int
            and row[0]==actor and isinstance(row[1],str)
            and row[1] in MESSAGES[destination] and type(row[2]) is int
            and now < row[2] <= now+TTL)

def _rows(request,actor,now):
    stored=request.session.get(KEY,{})
    if not isinstance(stored,dict): return {}
    return {dest:row for dest,row in stored.items()
            if dest in MESSAGES and _valid(row,dest,actor,now)}

def _store(request, rows):
    if rows:
        request.session[KEY]=rows
    elif KEY in request.session:
        request.session.pop(KEY)

def issue(request,actor,destination,code):
    if request.method!='POST' or destination not in MESSAGES or code not in MESSAGES[destination]:
        raise ValueError('invalid operation receipt')
    now=int(time.time())
    rows=_rows(request,actor,now)
    rows[destination]=[actor,code,now+TTL]
    _store(request,rows)

def consume(request,actor,destination):
    if request.method!='GET' or destination not in MESSAGES or KEY not in request.session:
        return ''
    now=int(time.time())
    rows=_rows(request,actor,now)
    row=rows.pop(destination,None)
    if rows!=request.session.get(KEY):
        _store(request,rows)
    return MESSAGES[destination][row[1]] if row else ''
