"""Read-only, deterministic personal next steps. No tracking or new data."""
from django.db import transaction
from django.db.models import Q,F
from django.utils import timezone
from .models import (Profile,Listing,Application,Agreement,Notification,RecoveryCode,
    MarketSubscription,ContactRequest,GroupInterest,CancellationProposal,TermsRevision,AgreementMilestone,CandidateInvitation)
from .services import lock_members
from .search import available_listings

GOALS=(
    ('Работа','seek_job','Ищу работу','hire','Создать вакансию','work'),
    ('Фриланс и услуги','seek_service','Ищу исполнителя','offer_service','Предлагаю услуги','freelance'),
    ('Обучение','seek_learning','Хочу научиться','teach','Могу научить','learning'),
)

@transaction.atomic
def guide(actor):
    member=lock_members(actor)[actor]
    now=timezone.now()
    profile=Profile.objects.filter(member_id=actor).first()
    has_profile=bool(profile and profile.headline.strip())
    has_skills=bool(profile and profile.skills.exists())
    active=available_listings(now).filter(owner_id=actor).exists()
    draft=Listing.objects.filter(owner_id=actor,status='draft').exists()
    has_watch=MarketSubscription.objects.filter(member_id=actor).exists()
    recovery=RecoveryCode.objects.filter(member_id=actor).exists()
    unread=Notification.objects.filter(member_id=actor,read_at__isnull=True).exists()
    incoming=Application.objects.filter(listing__owner_id=actor,member__active=True,status='pending').exists()
    stale=Application.objects.filter(member_id=actor,status='pending',listing__owner__active=True,
        listing__moderation_hidden=False,listing__status='active',listing__expires_at__gt=now).exclude(listing_content_revision=F('listing__content_revision')).exists()
    agreements=Agreement.objects.filter(Q(application__member_id=actor)|Q(application__listing__owner_id=actor))
    ongoing=agreements.filter(status__in=['active','amending','disputed']).exists()
    both_active=agreements.filter(application__member__active=True,application__listing__owner__active=True)
    decision=CancellationProposal.objects.filter(agreement__in=both_active,status='pending').exclude(proposed_by_id=actor).exists()
    decision=decision or TermsRevision.objects.filter(agreement__in=both_active,agreement__status='amending',status='pending').exclude(proposed_by_id=actor).exists()
    milestone=AgreementMilestone.objects.filter(agreement__in=both_active.filter(status='active').exclude(cancellationproposal__status='pending')).filter(Q(status='proposed')&~Q(proposed_by_id=actor)|Q(status='planned',responsible_id=actor)|Q(status='submitted')&~Q(responsible_id=actor)).exists()
    invites=CandidateInvitation.objects.filter(candidate_id=actor,status='pending',listing__owner__active=True,listing__moderation_hidden=False,listing__status='active',listing__expires_at__gt=now,listing_content_revision=F('listing__content_revision')).filter(listing_id__in=available_listings(now).values('pk')).exists()
    contacts=ContactRequest.objects.filter(recipient_id=actor,sender__active=True,status='pending').exists()
    attendance=GroupInterest.objects.filter(member_id=actor,group__capacity__gt=0,state='attendance_offered').exists()
    actions=[]
    def add(condition,title,description,route,fragment=''):
        if condition: actions.append({'title':title,'description':description,'route':route,'fragment':fragment})
    add(incoming,'Проверить входящие отклики','Посмотрите условия и решите, с кем продолжить сотрудничество.','workspace','#incoming')
    add(stale,'Проверить изменившиеся условия','Некоторые отклики требуют повторного подтверждения.','workspace','#outgoing')
    add(decision,'Рассмотреть предложение по договорённости','Проверьте предложенные изменения или взаимную отмену.','workspace','#agreements')
    add(attendance,'Подтвердить участие в обучении','Организатор предложил отметить ваше участие.','learning_catalog','?mode=mine')
    add(milestone,'Проверить этапы сотрудничества','Есть этапы, требующие согласования, выполнения или проверки.','workspace','#agreements')
    add(invites,'Рассмотреть приглашения на вакансии','Проверьте условия и решите, хотите ли откликнуться.','hiring_invitations')
    add(contacts,'Рассмотреть знакомства','Ответьте, только если хотите продолжить общение.','contacts')
    add(unread,'Посмотреть уведомления','Есть непрочитанные сообщения системы.','inbox')
    add(draft,'Продолжить работу с черновиком','Проверьте условия перед публикацией.','workspace','#publications')
    add(ongoing,'Открыть сотрудничество','Проверьте актуальные договорённости и промежуточный прогресс.','workspace','#agreements')
    current_actions=actions[:3]
    add(not has_profile or not has_skills,'Заполнить профиль','Укажите специализацию и навыки. Видимость и рекомендации включаются отдельно по желанию.','resume_builder')
    add(not active and not draft,'Создать потребность или предложение','Выберите направление или сначала изучите рынок.','publication_choices')
    add(not has_watch,'Настроить уведомления по интересам','Бесплатные уведомления только внутри AM HH; можно отключить в любое время.','interests')
    add(not recovery,'Подготовить резервный код','Сохраните новый код в безопасном месте, не отправляйте его другим людям.','recovery_issue')
    return {'current_actions':current_actions,'actions':actions[:6], 'more_actions':len(actions)>6, 'has_profile':has_profile,'has_skills':has_skills,'has_recovery':recovery,
        'has_publication':active,'has_watch':has_watch,'goals':GOALS,'newcomer':not has_profile and not Listing.objects.filter(owner_id=actor).exists() and not Application.objects.filter(member_id=actor).exists(),
        'is_admin':member.role=='central_admin','is_rep':member.role=='unit_representative'}
