from django.db import models
from django.conf import settings
from django.utils import timezone

class Member(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    active = models.BooleanField(default=False)
    unit = models.PositiveIntegerField()
    role = models.CharField(max_length=32, default='member')
    support_until = models.DateTimeField(null=True,blank=True)
    support_release=models.BooleanField(default=False)
    minimized_at = models.DateTimeField(null=True,blank=True)
    self_registered_at=models.DateTimeField(null=True,blank=True)
    registration_reviewed_at=models.DateTimeField(null=True,blank=True)
    registration_policy_version=models.CharField(max_length=64,blank=True,default='',db_default='')
    registration_policy_digest=models.CharField(max_length=64,blank=True,default='',db_default='')
    registration_adult_declared=models.BooleanField(default=False,db_default=False)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(minimized_at__isnull=True)|models.Q(active=False,user__isnull=True,unit=0,role='member',support_until__isnull=True),name='minimized_member_is_inert')]

class Listing(models.Model):
    employer_linked=models.BooleanField(default=False)
    company_name=models.CharField(max_length=120,blank=True,default='')
    moderation_hidden=models.BooleanField(default=False)
    owner = models.ForeignKey(Member, on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, default='freelance')
    intent = models.CharField(max_length=24,default='')
    format = models.CharField(max_length=16,default='unspecified')
    region=models.CharField(max_length=120,blank=True,default='')
    pay_mode=models.CharField(max_length=16,default='unspecified')
    pay_unit=models.CharField(max_length=16,default='unspecified')
    pay_min=models.PositiveIntegerField(default=0)
    pay_max=models.PositiveIntegerField(default=0)
    price_text = models.CharField(max_length=120,blank=True,default='')
    duration_text = models.CharField(max_length=120,blank=True,default='')
    status = models.CharField(max_length=16, default='active')
    title = models.CharField(max_length=120, blank=True, default='')
    description = models.TextField(blank=True, default='')
    skills = models.ManyToManyField('Skill', blank=True)
    capacity = models.PositiveIntegerField(default=1)
    revision = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField()
    content_revision = models.PositiveBigIntegerField(default=0)
    reminded_revision = models.PositiveIntegerField(null=True,blank=True)
    publish_nonce = models.UUIDField(null=True,blank=True)
    publish_digest = models.CharField(max_length=64,blank=True,default='')
    def save(self,*args,**kwargs):
        # Compatibility for synthetic legacy ORM fixtures; public authoring validates intent.
        if not self.intent:
            from .market_contract import LEGACY
            self.intent=LEGACY.get(self.kind,'')
        return super().save(*args,**kwargs)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(capacity__gte=1), name='positive_capacity'),
            models.CheckConstraint(condition=models.Q(kind='work',intent__in=['seek_job','hire'])|models.Q(kind='freelance',intent__in=['seek_service','offer_service'])|models.Q(kind='learning',intent__in=['seek_learning','teach']),name='valid_market_intent'),
            models.CheckConstraint(condition=models.Q(kind__in=['work','freelance'],format__in=['unspecified','remote','onsite','hybrid'])|models.Q(kind='learning',format__in=['unspecified','course','mentoring']),name='valid_market_format'),
            models.CheckConstraint(condition=models.Q(pay_mode__in=['unspecified','negotiable','free'],pay_unit='unspecified',pay_min=0,pay_max=0)|models.Q(pay_mode='range',pay_unit__in=['hour','month','project','session','course'],pay_min__gte=1,pay_max__gte=models.F('pay_min'),pay_max__lte=100000000),name='valid_listing_pay'),
            models.UniqueConstraint(fields=('owner','publish_nonce'),name='one_publication_per_nonce')]

class Application(models.Model):
    hiring_stage=models.CharField(max_length=16,default='new')
    listing = models.ForeignKey(Listing, on_delete=models.PROTECT)
    member = models.ForeignKey(Member, on_delete=models.PROTECT)
    listing_content_revision = models.PositiveBigIntegerField(default=0)
    accepted = models.BooleanField(default=False)
    status = models.CharField(max_length=16,default='pending')
    body = models.TextField(blank=True,default='')
    class Meta:
        constraints = [models.UniqueConstraint(fields=['listing','member'], name='one_application_per_member'),
            models.CheckConstraint(condition=models.Q(accepted=True,status='accepted')|models.Q(accepted=False,status__in=['pending','rejected','withdrawn']),name='consistent_application_state'),models.CheckConstraint(condition=models.Q(hiring_stage__in=['new','screening','interview']),name='valid_hiring_stage')]

class Agreement(models.Model):
    application = models.OneToOneField(Application, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, default='active')
    revision = models.PositiveIntegerField(default=1)
    terms = models.TextField(blank=True, default='')
    owner_role = models.CharField(max_length=16)
    applicant_role = models.CharField(max_length=16)
    initial_terms = models.TextField(null=True,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(owner_role='employer',applicant_role='jobseeker')|models.Q(owner_role='jobseeker',applicant_role='employer')|models.Q(owner_role='client',applicant_role='provider')|models.Q(owner_role='provider',applicant_role='client')|models.Q(owner_role='teacher',applicant_role='learner')|models.Q(owner_role='learner',applicant_role='teacher'),name='valid_agreement_roles')]

class Confirmation(models.Model):
    agreement = models.ForeignKey(Agreement, on_delete=models.PROTECT)
    member = models.ForeignKey(Member, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    evidence = models.CharField(max_length=32, default='accepted')
    class Meta:
        constraints = [models.UniqueConstraint(fields=['agreement','member','revision'], name='one_confirmation_per_revision')]

class OutboxEvent(models.Model):
    key = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=40)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default='pending')
    token = models.PositiveBigIntegerField(default=0)
    lease_until = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)
    available_at = models.DateTimeField(null=True)
    error_code = models.CharField(max_length=32, blank=True, default='')

class EventReceipt(models.Model):
    event = models.OneToOneField(OutboxEvent, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class RecoveryAction(models.Model):
    event = models.ForeignKey(OutboxEvent, on_delete=models.PROTECT)
    actor = models.ForeignKey(Member, on_delete=models.PROTECT)
    prior_token = models.PositiveBigIntegerField()
    prior_attempts = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['event','prior_token'], name='one_retry_per_failed_claim')]

class WorkerHeartbeat(models.Model):
    name = models.CharField(max_length=32, unique=True)
    last_tick = models.DateTimeField()

class TermsRevision(models.Model):
    agreement = models.ForeignKey(Agreement, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    proposed_by = models.ForeignKey(Member, on_delete=models.PROTECT)
    text = models.TextField()
    status = models.CharField(max_length=16, default='pending')
    class Meta:
        constraints = [models.UniqueConstraint(fields=['agreement','revision'], name='one_terms_revision')]

class TermsApproval(models.Model):
    proposal = models.ForeignKey(TermsRevision, on_delete=models.PROTECT)
    member = models.ForeignKey(Member, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['proposal','member'], name='one_terms_approval')]

class Skill(models.Model):
    name = models.CharField(max_length=120, unique=True)

class Profile(models.Model):
    resume_experience=models.JSONField(default=list,blank=True)
    resume_education=models.JSONField(default=list,blank=True)
    resume_projects=models.JSONField(default=list,blank=True)
    desired_salary=models.PositiveIntegerField(null=True,blank=True)
    employer_discoverable=models.BooleanField(default=False)
    employer_name=models.CharField(max_length=120,blank=True,default='')
    employer_about=models.TextField(blank=True,default='')
    reputation_opt_in=models.BooleanField(default=False)
    display_name=models.CharField(max_length=120,blank=True,default='')
    education=models.TextField(blank=True,default='')
    portfolio=models.TextField(blank=True,default='')
    work_format=models.CharField(max_length=16,blank=True,default='')
    moderation_hidden=models.BooleanField(default=False)
    revision = models.PositiveBigIntegerField(default=1)
    member = models.OneToOneField(Member, on_delete=models.PROTECT)
    headline = models.CharField(max_length=120)
    experience = models.TextField(blank=True,default='')
    interests = models.TextField(blank=True,default='')
    region = models.CharField(max_length=120,blank=True,default='')
    contact_opt_in = models.BooleanField(default=False)
    summary = models.TextField(blank=True, default='')
    discoverable = models.BooleanField(default=False)
    recommendations_opt_in = models.BooleanField(default=False)
    open_until = models.DateTimeField(null=True, blank=True)
    skills = models.ManyToManyField(Skill, blank=True)

class Message(models.Model):
    agreement = models.ForeignKey(Agreement, on_delete=models.PROTECT)
    sender = models.ForeignKey(Member, on_delete=models.PROTECT)
    nonce = models.UUIDField()
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['agreement','sender','nonce'], name='one_message_per_nonce')]

class Review(models.Model):
    aggregate_consent=models.BooleanField(default=False)
    agreement = models.ForeignKey(Agreement, on_delete=models.PROTECT)
    author = models.ForeignKey(Member, on_delete=models.PROTECT)
    score = models.PositiveSmallIntegerField()
    body = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['agreement','author'],name='one_review_per_author'),
            models.CheckConstraint(condition=models.Q(score__gte=1,score__lte=5),name='review_score_range'),
        ]

class Initiative(models.Model):
    created_at = models.DateTimeField(default=timezone.now)
    author = models.ForeignKey('member', on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    description = models.TextField()
    status = models.CharField(max_length=16, default='open')
    listing = models.OneToOneField('listing', on_delete=models.PROTECT, null=True, blank=True)

class InitiativeVote(models.Model):
    initiative = models.ForeignKey('initiative', on_delete=models.PROTECT)
    member = models.ForeignKey('member', on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=('initiative','member'), name='one_initiative_vote')]

class LearningGroup(models.Model):
    minimum=models.PositiveSmallIntegerField(default=0)
    closure_reason=models.CharField(max_length=32,blank=True,default='')
    capacity=models.PositiveSmallIntegerField(default=0)
    start_on=models.DateField(null=True,blank=True)
    end_on=models.DateField(null=True,blank=True)
    schedule=models.CharField(max_length=240,blank=True,default='')
    topic=models.CharField(max_length=120,blank=True,default='')
    revision=models.PositiveIntegerField(default=1)
    organizer = models.ForeignKey('member', on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    description = models.TextField()
    status = models.CharField(max_length=16, default='forming')

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(capacity=0,start_on__isnull=True,end_on__isnull=True)|models.Q(capacity__gte=2,capacity__lte=100,start_on__isnull=False,end_on__isnull=False,end_on__gte=models.F('start_on')),name='valid_group_schedule'),models.CheckConstraint(condition=models.Q(capacity=0,minimum=0)|models.Q(capacity__gte=2,minimum__gte=2,minimum__lte=models.F('capacity')),name='valid_group_minimum')]

class GroupInterest(models.Model):
    state=models.CharField(max_length=24,default='interested')
    queued_at=models.DateTimeField(null=True,blank=True)
    group = models.ForeignKey('learninggroup', on_delete=models.PROTECT)
    member = models.ForeignKey('member', on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=('group','member'), name='one_group_interest'),models.CheckConstraint(condition=models.Q(state__in=['interested','enrolled','waitlisted','withdrawn','attendance_offered','completed','attendance_declined']),name='valid_group_interest_state')]

class Gratitude(models.Model):
    agreement = models.ForeignKey('agreement', on_delete=models.PROTECT)
    member = models.ForeignKey('member', on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=('agreement','member'), name='one_gratitude')]

class SupportTicket(models.Model):
    submit_nonce = models.UUIDField(null=True,blank=True)
    final_reply = models.TextField(blank=True,default='')
    replied_at = models.DateTimeField(null=True,blank=True)
    escalated_at = models.DateTimeField(null=True,blank=True)
    author = models.ForeignKey('member', on_delete=models.PROTECT)
    assignee = models.ForeignKey('member', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    conflict_member = models.ForeignKey(Member,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    category = models.CharField(max_length=20)
    body = models.TextField()
    status = models.CharField(max_length=16, default='open')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=('author','submit_nonce'),name='one_feedback_submission')]

class Invitation(models.Model):
    issuer = models.ForeignKey(Member,on_delete=models.PROTECT)
    unit = models.PositiveIntegerField()
    digest = models.CharField(max_length=64,unique=True)
    expires_at = models.DateTimeField()
    used_by = models.OneToOneField(Member,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    admission_version=models.CharField(max_length=64,blank=True,default='',db_default='')
    admission_digest=models.CharField(max_length=64,blank=True,default='',db_default='')
    adult_declared=models.BooleanField(default=False,db_default=False)
    admission_at=models.DateTimeField(null=True,blank=True)

class MembershipDecision(models.Model):
    member = models.OneToOneField(Member,on_delete=models.PROTECT,related_name='+')
    reviewer = models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    approved = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

class Notification(models.Model):
    member = models.ForeignKey(Member,on_delete=models.PROTECT)
    key = models.CharField(max_length=160)
    kind = models.CharField(max_length=32)
    object_id = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=('member','key'),name='one_notification_key')]
        indexes = [models.Index(fields=('member','kind','created_at'),name='notif_member_kind_time')]

class AutomationRules(models.Model):
    revision = models.PositiveIntegerField(default=0)
    group_min = models.PositiveIntegerField(default=5)
    ticket_capacity = models.PositiveIntegerField(default=20)
    initiative_daily = models.PositiveIntegerField(default=5)
    ticket_daily = models.PositiveIntegerField(default=20)
    listing_days = models.PositiveIntegerField(default=30)
    reminder_days = models.PositiveIntegerField(default=7)

class AgreementDispute(models.Model):
    agreement = models.ForeignKey(Agreement,on_delete=models.PROTECT)
    ticket = models.OneToOneField(SupportTicket,on_delete=models.PROTECT,related_name='dispute')
    revision = models.PositiveIntegerField()
    status = models.CharField(max_length=16,default='open')
    resolution = models.CharField(max_length=16,blank=True,default='')
    reason = models.TextField(blank=True,default='')
    resolver = models.ForeignKey(Member,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    resolved_at = models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=('agreement',),condition=models.Q(status='open'),name='one_open_dispute')]

class InitiativeDecision(models.Model):
    initiative = models.OneToOneField(Initiative,on_delete=models.PROTECT,related_name='decision')
    reviewer = models.ForeignKey(Member,on_delete=models.PROTECT)
    reason = models.TextField()
    votes_snapshot = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)


class MarketSubscription(models.Model):
    member=models.ForeignKey(Member,on_delete=models.PROTECT)
    skill=models.ForeignKey(Skill,on_delete=models.PROTECT)
    intent=models.CharField(max_length=24)
    format=models.CharField(max_length=16,default='unspecified')
    next_scan_at=models.DateTimeField(default=timezone.now,db_index=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=('member','skill','intent','format'),name='one_market_subscription')]

class RecurringNeed(models.Model):
    listing=models.OneToOneField(Listing,on_delete=models.PROTECT,related_name='recurrence')
    interval_days=models.PositiveSmallIntegerField(default=0)
    revision=models.PositiveIntegerField(default=1)
    next_due=models.DateTimeField(null=True,blank=True,db_index=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(interval_days=0,next_due__isnull=True)|models.Q(interval_days__in=[7,30,90],next_due__isnull=False),name='valid_recurrence_schedule')]


class MarketSnapshot(models.Model):
    as_of=models.DateField()
    markets=models.JSONField(default=list)
    profiles=models.JSONField(default=list)
    markets_suppressed=models.BooleanField(default=False)
    profiles_suppressed=models.BooleanField(default=False)


class AuthAttemptBucket(models.Model):
    bucket=models.PositiveSmallIntegerField(primary_key=True)
    window_started=models.DateTimeField()
    failures=models.PositiveSmallIntegerField(default=0)


class RecoveryCode(models.Model):
    member=models.OneToOneField(Member,on_delete=models.CASCADE)
    digest=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)


class PrivacyRequest(models.Model):
    member=models.ForeignKey(Member,on_delete=models.PROTECT)
    status=models.CharField(max_length=16,default='requested')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    acknowledged_by=models.ForeignKey(Member,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    acknowledged_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(status__in=['requested','acknowledged','cancelled','minimized']),name='valid_privacy_request_status'),
            models.UniqueConstraint(fields=('member',),condition=models.Q(status__in=['requested','acknowledged']),name='one_open_privacy_request'),
        ]


class AdminAction(models.Model):
    actor=models.ForeignKey(Member,on_delete=models.PROTECT)
    action=models.CharField(max_length=32)
    object_id=models.PositiveBigIntegerField()
    details=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)


class FinanceReport(models.Model):
    period=models.DateField()
    revision=models.PositiveIntegerField()
    publisher=models.ForeignKey(Member,on_delete=models.PROTECT)
    opening_kopecks=models.PositiveBigIntegerField()
    donations_kopecks=models.PositiveBigIntegerField()
    expenses_kopecks=models.PositiveBigIntegerField()
    monthly_cost_kopecks=models.PositiveBigIntegerField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=('period','revision'),name='one_finance_report_revision'),
            models.CheckConstraint(condition=models.Q(revision__gte=1),name='finance_positive_revision'),
            models.CheckConstraint(condition=models.Q(expenses_kopecks__lte=models.F('opening_kopecks')+models.F('donations_kopecks')),name='finance_nonnegative_closing'),
        ]


class InitiativeReviewGrant(models.Model):
    initiative=models.ForeignKey(Initiative,on_delete=models.PROTECT)
    grantor=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    reviewer=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    expires_at=models.DateTimeField()
    revoked_at=models.DateTimeField(null=True,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=('initiative',),condition=models.Q(revoked_at__isnull=True),name='one_current_initiative_review_grant'),
            models.CheckConstraint(condition=~models.Q(grantor=models.F('reviewer')),name='initiative_grant_not_self')]

class InitiativeAcceptance(models.Model):
    initiative=models.OneToOneField(Initiative,on_delete=models.PROTECT)
    agreement=models.ForeignKey(Agreement,on_delete=models.PROTECT)
    reviewer=models.ForeignKey(Member,on_delete=models.PROTECT)
    grant=models.ForeignKey(InitiativeReviewGrant,on_delete=models.PROTECT,null=True,blank=True)
    decision=models.CharField(max_length=20)
    reason=models.TextField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(decision__in=['accepted','changes_requested']),name='valid_initiative_acceptance')]


class TicketAppeal(models.Model):
    source=models.OneToOneField(SupportTicket,on_delete=models.PROTECT,related_name='submitted_appeal')
    ticket=models.OneToOneField(SupportTicket,on_delete=models.PROTECT,related_name='appeal_case')
    decision=models.CharField(max_length=20,blank=True,default='')
    reason=models.TextField(blank=True,default='')
    reviewer=models.ForeignKey(Member,on_delete=models.PROTECT,null=True,blank=True)
    resolved_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(decision__in=['','upheld','review_needed']),name='valid_appeal_decision')]


class RequestBudgetBucket(models.Model):
    bucket=models.PositiveIntegerField(primary_key=True)
    window_started=models.DateTimeField()
    used=models.PositiveSmallIntegerField(default=0)


class ContactRequest(models.Model):
    sender=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    recipient=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    body=models.TextField()
    reply=models.TextField(blank=True,default='')
    status=models.CharField(max_length=16,default='pending')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=~models.Q(sender=models.F('recipient')),name='contact_not_self'),
            models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','declined','withdrawn']),name='contact_valid_state'),
            models.UniqueConstraint(fields=('sender','recipient'),name='one_contact_per_direction'),
        ]


class ContentReport(models.Model):
    ticket=models.OneToOneField(SupportTicket,on_delete=models.PROTECT)
    listing=models.ForeignKey(Listing,on_delete=models.PROTECT,null=True,blank=True)
    profile=models.ForeignKey(Profile,on_delete=models.PROTECT,null=True,blank=True)
    decision=models.CharField(max_length=16,blank=True,default='')
    reason=models.TextField(blank=True,default='')
    decided_at=models.DateTimeField(null=True,blank=True)
    restored_at=models.DateTimeField(null=True,blank=True)
    restore_reason=models.TextField(blank=True,default='')
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(listing__isnull=False,profile__isnull=True)|models.Q(listing__isnull=True,profile__isnull=False),name='content_report_one_target'),
            models.CheckConstraint(condition=models.Q(decision__in=['','hide','keep']),name='content_report_valid_decision'),
        ]


class ContactBlock(models.Model):
    owner=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    target=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=~models.Q(owner=models.F('target')),name='contact_block_not_self'),
            models.UniqueConstraint(fields=('owner','target'),name='one_contact_block_pair'),
        ]


class AdminHandover(models.Model):
    source_proof=models.CharField(max_length=64,blank=True,default='')
    source=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    target=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    status=models.CharField(max_length=16,default='pending')
    created_at=models.DateTimeField(auto_now_add=True)
    expires_at=models.DateTimeField()
    decided_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=~models.Q(source=models.F('target')),name='handover_not_self'),
            models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','cancelled','declined','expired']),name='handover_valid_state'),
            models.UniqueConstraint(fields=('source',),condition=models.Q(status='pending'),name='one_pending_admin_handover'),
        ]


class FavoriteListing(models.Model):
    member=models.ForeignKey(Member,on_delete=models.PROTECT)
    listing=models.ForeignKey(Listing,on_delete=models.CASCADE)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=('member','listing'),name='one_favorite_listing')]

class SavedSearch(models.Model):
    member=models.ForeignKey(Member,on_delete=models.PROTECT)
    query=models.CharField(max_length=120,blank=True,default='')
    kind=models.CharField(max_length=16,default='all')
    side=models.CharField(max_length=16,default='all')
    format=models.CharField(max_length=16,default='all')
    created_at=models.DateTimeField(auto_now_add=True)
    region=models.CharField(max_length=120,blank=True,default='')
    pay_mode=models.CharField(max_length=16,default='unspecified')
    pay_unit=models.CharField(max_length=16,default='unspecified')
    pay_min=models.PositiveIntegerField(default=0)
    pay_max=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(fields=('member','query','kind','side','format','region','pay_mode','pay_unit','pay_min','pay_max'),name='one_saved_search')]


class CancellationProposal(models.Model):
    agreement=models.ForeignKey(Agreement,on_delete=models.PROTECT)
    proposed_by=models.ForeignKey(Member,on_delete=models.PROTECT)
    revision=models.PositiveIntegerField()
    reason=models.TextField()
    status=models.CharField(max_length=16,default='pending')
    created_at=models.DateTimeField(auto_now_add=True)
    decided_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','declined','withdrawn','superseded']),name='valid_cancellation_status'),
            models.UniqueConstraint(fields=('agreement',),condition=models.Q(status='pending'),name='one_pending_cancellation'),
            models.UniqueConstraint(fields=('agreement','revision'),name='one_cancellation_revision'),
        ]


class AgreementMilestone(models.Model):
    agreement=models.ForeignKey(Agreement,on_delete=models.PROTECT)
    proposed_by=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    responsible=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    title=models.CharField(max_length=160)
    due_date=models.DateField(null=True,blank=True)
    status=models.CharField(max_length=16,default='proposed')
    revision=models.PositiveIntegerField(default=1)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(status__in=['proposed','planned','submitted','done','declined','withdrawn']),name='valid_milestone_status'),
            models.CheckConstraint(condition=models.Q(revision__gte=1),name='positive_milestone_revision'),
        ]


class TicketHandoff(models.Model):
    automatic=models.BooleanField(default=False)
    ticket=models.ForeignKey(SupportTicket,on_delete=models.PROTECT)
    source=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    target=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    reason=models.CharField(max_length=1000)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=~models.Q(source=models.F('target')),name='ticket_handoff_not_self')]


class ContentAppeal(models.Model):
    source=models.OneToOneField(ContentReport,on_delete=models.PROTECT)
    ticket=models.OneToOneField(SupportTicket,on_delete=models.PROTECT)
    decision=models.CharField(max_length=16,blank=True,default='')
    reason=models.TextField(blank=True,default='')
    reviewer=models.ForeignKey(Member,on_delete=models.PROTECT,null=True,blank=True)
    resolved_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(decision__in=['','upheld','restored']),name='valid_content_appeal_decision')]


class MarketWeek(models.Model):
    week=models.DateField(unique=True)
    observed_at=models.DateTimeField()
    rows=models.JSONField(default=list)
    suppressed=models.BooleanField(default=False)


class BudgetPlan(models.Model):
    period=models.DateField()
    revision=models.PositiveIntegerField()
    author=models.ForeignKey(Member,on_delete=models.PROTECT,related_name='+')
    reviewer=models.ForeignKey(Member,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    status=models.CharField(max_length=16,default='pending')
    infrastructure=models.PositiveBigIntegerField(default=0)
    support=models.PositiveBigIntegerField(default=0)
    development=models.PositiveBigIntegerField(default=0)
    other=models.PositiveBigIntegerField(default=0)
    expected_donations=models.PositiveBigIntegerField(default=0)
    reason=models.CharField(max_length=1000,blank=True,default='')
    created_at=models.DateTimeField(auto_now_add=True)
    decided_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=('period','revision'),name='one_budget_revision'),
            models.UniqueConstraint(fields=('period',),condition=models.Q(status='pending'),name='one_pending_budget'),
            models.CheckConstraint(condition=models.Q(revision__gte=1),name='positive_budget_revision'),
            models.CheckConstraint(condition=models.Q(status__in=['pending','approved','rejected','withdrawn']),name='valid_budget_status'),
            models.CheckConstraint(condition=models.Q(reviewer__isnull=True)|~models.Q(author=models.F('reviewer')),name='independent_budget_reviewer'),
        ]


class FinanceReview(models.Model):
    report=models.OneToOneField(FinanceReport,on_delete=models.PROTECT)
    reviewer=models.ForeignKey(Member,on_delete=models.PROTECT)
    decision=models.CharField(max_length=16)
    reason=models.CharField(max_length=1000)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(decision__in=['checked','discrepancy']),name='valid_finance_review')]

class CandidateInvitation(models.Model):
    listing=models.ForeignKey(Listing,on_delete=models.PROTECT)
    candidate=models.ForeignKey(Member,on_delete=models.PROTECT)
    listing_content_revision=models.PositiveBigIntegerField()
    status=models.CharField(max_length=16,default='pending')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=('listing','candidate'),name='one_candidate_invite_per_listing'),
            models.CheckConstraint(condition=models.Q(status__in=['pending','accepted','declined','withdrawn']),name='valid_candidate_invite_state'),
        ]

class ApplicationMessage(models.Model):
    application=models.ForeignKey(Application,on_delete=models.PROTECT)
    sender=models.ForeignKey(Member,on_delete=models.PROTECT)
    nonce=models.UUIDField()
    body=models.TextField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=('application','sender','nonce'),name='one_application_message_nonce')]
        indexes=[models.Index(fields=('application','id'),name='app_message_thread_idx'),models.Index(fields=('sender','created_at'),name='app_message_sender_time')]

class ResumeDraft(models.Model):
    member=models.OneToOneField(Member,on_delete=models.PROTECT)
    profile_revision=models.PositiveBigIntegerField(default=0)
    revision=models.PositiveBigIntegerField(default=1)
    step=models.PositiveSmallIntegerField(default=1)
    data=models.JSONField(default=dict)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(step__gte=1,step__lte=5),name='valid_resume_step')]

class Avatar(models.Model):
    member=models.ForeignKey(Member,on_delete=models.PROTECT)
    kind=models.CharField(max_length=8)
    png=models.BinaryField(max_length=45000)
    version=models.UUIDField(editable=False)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=('member','kind'),name='one_avatar_per_kind'),
            models.CheckConstraint(condition=models.Q(kind__in=['person','company']),name='valid_avatar_kind'),
        ]
