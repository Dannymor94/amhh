"""Private professional dashboard; no publication of existing private reviews."""
from django.db import transaction
from django.db.models import Q,F,Case,When,Count,Avg,CharField,Exists,OuterRef
from django.utils import timezone
from .models import Profile,Listing,Application,Agreement,Review
from .services import lock_members

ROLE_LABELS={'employer':'Работодатель','jobseeker':'Соискатель','client':'Заказчик','provider':'Исполнитель','teacher':'Преподаватель','learner':'Ученик'}

@transaction.atomic
def personal_profile(actor):
    lock_members(actor)
    person=Profile.objects.filter(member_id=actor).first()
    own=Listing.objects.filter(owner_id=actor)
    agreements=Agreement.objects.filter(Q(application__member_id=actor)|Q(application__listing__owner_id=actor))
    # Preserve bilateral review disclosure: even the recipient cannot see a
    # counterpart score before they have submitted their own review.
    submitted=Review.objects.filter(agreement_id=OuterRef('agreement_id'),author_id=actor)
    received=Review.objects.filter(agreement__in=agreements.filter(status='completed')).exclude(author_id=actor).filter(Exists(submitted))
    ratings=list(received.annotate(role=Case(When(agreement__application__listing__owner_id=actor,then=F('agreement__owner_role')),default=F('agreement__applicant_role'),output_field=CharField())).values('role').annotate(count=Count('pk'),average=Avg('score')).order_by('role'))
    for rating in ratings: rating['label']=ROLE_LABELS.get(rating['role'],'Сотрудничество')
    return {'person':person,'skills':list(person.skills.order_by('name').values_list('name',flat=True)[:20]) if person else [],
        'active_count':own.filter(status='active',moderation_hidden=False,expires_at__gt=timezone.now()).count(),
        'vacancies_count':own.filter(intent='hire',status='active',moderation_hidden=False,expires_at__gt=timezone.now()).count(),
        'incoming_count':Application.objects.filter(listing__owner_id=actor,member__active=True,status='pending').count(),
        'outgoing_count':Application.objects.filter(member_id=actor).count(),
        'completed_count':agreements.filter(status='completed').count(),'ratings':ratings}
