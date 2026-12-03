"""Semantic contract: publication intent is not a participant's permanent role."""
INTENTS={
    'seek_job': ('work','demand','jobseeker','employer'),
    'hire': ('work','offer','employer','jobseeker'),
    'seek_service': ('freelance','demand','client','provider'),
    'offer_service': ('freelance','offer','provider','client'),
    'seek_learning': ('learning','demand','learner','teacher'),
    'teach': ('learning','offer','teacher','learner'),
}
LEGACY={'work':'hire','freelance':'seek_service','learning':'teach'}
LABELS={'seek_job':'Ищу работу','hire':'Ищу сотрудника','seek_service':'Ищу исполнителя','offer_service':'Предлагаю услуги','seek_learning':'Хочу научиться','teach':'Могу научить'}
EVIDENCE={'jobseeker':'started','employer':'hired','client':'accepted','provider':'accepted','learner':'attended','teacher':'delivered'}
FORMATS={'work':{'unspecified','remote','onsite','hybrid'},'freelance':{'unspecified','remote','onsite','hybrid'},'learning':{'unspecified','course','mentoring'}}
def contract(kind,intent):
    row=INTENTS.get(intent)
    if row is None or row[0]!=kind:
        raise ValueError('invalid market intent')
    return row
def evidence_for_agreement(row,actor):
    app=row.application
    if actor==app.listing.owner_id: return EVIDENCE.get(row.owner_role)
    if actor==app.member_id: return EVIDENCE.get(row.applicant_role)
    return None
