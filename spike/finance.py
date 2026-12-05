"""Synthetic aggregate reporting, not a payment system or accounting ledger."""
from datetime import date
from decimal import Decimal
from django.db import connection,transaction
from django.utils import timezone
from .models import FinanceReport,FinanceReview,Member
from .services import lock_members,Rejected
from .paging import page_rows

FIELDS=('opening_kopecks','donations_kopecks','expenses_kopecks','monthly_cost_kopecks')
MAX_AMOUNT=100_000_000_000  # explicit bounded synthetic report value
LOCK=7412212

def format_amount(n):
    return f'{Decimal(n)/100:,.2f}'.replace(',',' ').replace('.',',')

def decorate(row):
    closing=row.opening_kopecks+row.donations_kopecks-row.expenses_kopecks
    cost=row.monthly_cost_kopecks
    review=FinanceReview.objects.filter(report=row).first()
    return {'review_state':review.decision if review else '', 'id':row.pk,'period':row.period,'revision':row.revision,'created_at':row.created_at,
        'opening':format_amount(row.opening_kopecks),'donations':format_amount(row.donations_kopecks),
        'expenses':format_amount(row.expenses_kopecks),'closing':format_amount(closing),
        'monthly_cost':format_amount(cost),'target':format_amount(cost*3) if cost else None,
        'shortfall':format_amount(max(0,cost*3-closing)) if cost else None,
        'target_met':closing>=cost*3 if cost else None,
        'coverage':f'{Decimal(closing)/Decimal(cost):.1f}' if cost else None}

def valid_period(period):
    return type(period) is date and period.day==1 and period.year>=2020 and period<=timezone.now().date().replace(day=1)

@transaction.atomic
def publish(actor,period,expected_revision,data):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    if not valid_period(period) or type(expected_revision) is not int or expected_revision<0:
        raise Rejected('invalid period or revision')
    if set(data)!=set(FIELDS) or any(type(v) is not int or not 0<=v<=MAX_AMOUNT for v in data.values()):
        raise Rejected('invalid amounts')
    if data['expenses_kopecks']>data['opening_kopecks']+data['donations_kopecks']:
        raise Rejected('negative closing reserve')
    # Serialize even first publication for a month. No rewrite of old reports.
    with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s)',[LOCK])
    prior=FinanceReport.objects.filter(period=period).order_by('-revision').first()
    revision=prior.revision if prior else 0
    if expected_revision!=revision: raise Rejected('stale report')
    row=FinanceReport.objects.create(period=period,revision=revision+1,publisher_id=actor,**data)
    from .admin_actions import append
    append(actor,'finance_published',row.pk)
    return row

@transaction.atomic
def reports(actor,period,page=1):
    member=lock_members(actor)[actor]
    # One latest revision per reporting month; separate history for selected month.
    qs=FinanceReport.objects.order_by('-period','-revision').distinct('period')
    latest,pager=page_rows(qs,12,page)
    selected=FinanceReport.objects.filter(period=period).order_by('-revision').first()
    from .budget import month_offset
    rows=[]
    for r in latest:
        item=decorate(r)
        item['can_review']=member.role=='central_admin' and r.publisher_id!=actor and not item['review_state']
        previous=FinanceReport.objects.filter(period=month_offset(r.period,-1)).order_by('-revision').first()
        delta=r.opening_kopecks-(previous.opening_kopecks+previous.donations_kopecks-previous.expenses_kopecks) if previous else None
        item['reconciliation']='unknown' if delta is None else 'matched' if delta==0 else 'mismatch'
        item['reconciliation_delta']=format_amount(delta) if delta is not None else None
        rows.append(item)
    return {'rows':rows,'pager':pager,'selected':selected,
        'can_publish':member.role=='central_admin'}

@transaction.atomic
def revisions(actor,period,page=1):
    lock_members(actor)
    if not valid_period(period): raise Rejected('invalid period')
    rows,pager=page_rows(FinanceReport.objects.filter(period=period).order_by('-revision'),30,page)
    return [decorate(r) for r in rows],pager


@transaction.atomic
def review_report(actor,pk,decision,reason):
    """Review exact current report; not a banking attestation."""
    from .community import text_value
    if decision not in {'checked','discrepancy'}: raise Rejected('invalid review')
    reason=text_value(reason,1000)
    publisher=FinanceReport.objects.filter(pk=pk).values_list('publisher_id',flat=True).first()
    if publisher is None or actor==publisher: raise Rejected('not independent')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in={actor,publisher}).order_by('pk')}
    if set(members)!={actor,publisher} or not members[actor].active or members[actor].role!='central_admin': raise Rejected('not authorized')
    with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s)',[LOCK])
    row=FinanceReport.objects.filter(pk=pk,publisher_id=publisher).first()
    if row is None or FinanceReport.objects.filter(period=row.period,revision__gt=row.revision).exists() or FinanceReview.objects.filter(report=row).exists(): raise Rejected('stale or reviewed')
    item=FinanceReview.objects.create(report=row,reviewer_id=actor,decision=decision,reason=reason)
    from .admin_actions import append
    append(actor,'finance_reviewed',item.pk)
    return item
