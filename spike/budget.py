"""Synthetic planning and independent review, no authorization of spending."""
from datetime import date,timedelta
from django.db import connection,transaction
from django.utils import timezone
from .models import BudgetPlan,FinanceReport,FinanceReview,Member
from .finance import format_amount,MAX_AMOUNT,LOCK
from .services import lock_members,Rejected
from .community import text_value
from .admin_actions import append
from .paging import page_rows

CATEGORIES=('infrastructure','support','development','other')
FIELDS=(*CATEGORIES,'expected_donations')
LABELS={'infrastructure':'Инфраструктура','support':'Поддержка','development':'Развитие','other':'Прочее','expected_donations':'Ожидаемые пожертвования'}

def month_offset(period,months):
    year,idx=divmod(period.year*12+period.month-1+months,12)
    return date(year,idx+1,1)

def valid_period(period):
    today=timezone.localdate().replace(day=1)
    return type(period) is date and period.day==1 and today<=period<=month_offset(today,12)

@transaction.atomic
def propose(actor,period,revision,data):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    if not valid_period(period) or type(revision) is not int or set(data)!=set(FIELDS) or any(type(v) is not int or not 0<=v<=MAX_AMOUNT for v in data.values()): raise Rejected('invalid plan')
    if sum(data[k] for k in CATEGORIES)>MAX_AMOUNT: raise Rejected('plan limit')
    with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s)',[LOCK])
    prior=BudgetPlan.objects.filter(period=period).order_by('-revision').first()
    if revision!=(prior.revision if prior else 0) or (prior and prior.status=='pending'): raise Rejected('stale or pending plan')
    if revision>=100: raise Rejected('version limit')
    row=BudgetPlan.objects.create(period=period,revision=revision+1,author_id=actor,**data)
    append(actor,'budget_proposed',row.pk)
    return row

@transaction.atomic
def decide(actor,pk,action,reason):
    if action not in {'approve','reject','withdraw'}: raise Rejected('invalid decision')
    reason=text_value(reason,1000)
    author=BudgetPlan.objects.filter(pk=pk).values_list('author_id',flat=True).first()
    if author is None: raise Rejected('not found')
    ids={actor,author}
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if set(members)!=ids or not members[actor].active or members[actor].role!='central_admin': raise Rejected('not authorized')
    with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s)',[LOCK])
    row=BudgetPlan.objects.select_for_update().filter(pk=pk,status='pending',author_id=author).first()
    if row is None or (actor==author)!=(action=='withdraw'): raise Rejected('not independent or stale')
    if action=='approve' and (not members[author].active or members[author].role!='central_admin' or not valid_period(row.period)): raise Rejected('stale author or period')
    row.status={'approve':'approved','reject':'rejected','withdraw':'withdrawn'}[action]
    row.reviewer_id=None if action=='withdraw' else actor
    row.reason=reason;row.decided_at=timezone.now()
    row.save(update_fields=['status','reviewer','reason','decided_at'])
    append(actor,'budget_'+row.status,row.pk)
    return row

def decorate(row,actor,admin):
    total=sum(getattr(row,k) for k in CATEGORIES)
    prior=FinanceReport.objects.filter(period=month_offset(row.period,-1)).order_by('-revision').first()
    actual=FinanceReport.objects.filter(period=row.period).order_by('-revision').first()
    opening=prior.opening_kopecks+prior.donations_kopecks-prior.expenses_kopecks if prior else None
    forecast=opening+row.expected_donations-total if opening is not None else None
    effective=row.status=='approved' and not BudgetPlan.objects.filter(period=row.period,status='approved',revision__gt=row.revision).exists()
    def provenance(report):
        if report is None: return None
        state=FinanceReview.objects.filter(report=report).values_list('decision',flat=True).first()
        return {'period':report.period,'revision':report.revision,'review_state':state or 'unreviewed'}
    return {'effective':effective,'prior_report':provenance(prior),'actual_report':provenance(actual),'id':row.pk,'period':row.period,'revision':row.revision,'status':row.status,
        'categories':[(LABELS[k],format_amount(getattr(row,k))) for k in CATEGORIES],
        'total':format_amount(total),'donations':format_amount(row.expected_donations),
        'opening':format_amount(opening) if opening is not None else None,
        'forecast':format_amount(forecast) if forecast is not None else None,
        'reserve_target':format_amount(total*3) if total else None,
        'reserve_gap':format_amount(max(0,total*3-forecast)) if total and forecast is not None else None,
        'variance':format_amount(actual.expenses_kopecks-total) if actual else None,
        'reason':row.reason if admin else '',
        'can_decide':admin and row.status=='pending' and row.author_id!=actor,
        'can_withdraw':admin and row.status=='pending' and row.author_id==actor}

@transaction.atomic
def page(actor,period,page=1):
    admin=lock_members(actor)[actor].role=='central_admin'
    qs=BudgetPlan.objects.all() if admin else BudgetPlan.objects.filter(status='approved')
    rows,pager=page_rows(qs.order_by('-period','-revision'),12,page)
    latest=BudgetPlan.objects.filter(period=period).order_by('-revision').first() if admin else None
    return {'rows':[decorate(row,actor,admin) for row in rows],'pager':pager,'admin':admin,'selected':latest}
