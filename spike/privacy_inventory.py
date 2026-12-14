"""Engineering inventory, not an approved legal or retention policy.

All concrete persisted models must be classified. No data rows are queried.
A category identifies the review required, not permission to erase records.
"""
from django.apps import apps

GROUPS={
    'account_and_membership': (
        'auth.User','spike.Member','spike.Invitation','spike.MembershipDecision',
        'spike.AdminHandover',
    ),
    'credentials_and_abuse_controls': (
        'sessions.Session','spike.RecoveryCode','spike.AuthAttemptBucket',
        'spike.RequestBudgetBucket',
    ),
    'personal_profile_and_preferences': (
        'spike.Profile','spike.Avatar','spike.ResumeDraft','spike.MarketSubscription',
        'spike.FavoriteListing','spike.SavedSearch','spike.ContactBlock',
    ),
    'shared_activity_and_content': (
        'spike.Listing','spike.Application','spike.Agreement','spike.Confirmation',
        'spike.TermsRevision','spike.TermsApproval','spike.Message','spike.Review',
        'spike.Initiative','spike.InitiativeVote','spike.LearningGroup',
        'spike.GroupInterest','spike.Gratitude','spike.RecurringNeed',
        'spike.ContactRequest','spike.CancellationProposal','spike.AgreementMilestone',
        'spike.CandidateInvitation','spike.ApplicationMessage',
    ),
    'support_moderation_and_accountability': (
        'spike.SupportTicket','spike.AgreementDispute','spike.InitiativeDecision',
        'spike.PrivacyRequest','spike.AdminAction','spike.InitiativeReviewGrant',
        'spike.InitiativeAcceptance','spike.TicketAppeal','spike.ContentReport',
        'spike.TicketHandoff','spike.ContentAppeal','spike.RecoveryAction',
        'spike.FinanceReport','spike.BudgetPlan','spike.FinanceReview',
    ),
    'derived_and_operational': (
        'spike.OutboxEvent','spike.EventReceipt','spike.WorkerHeartbeat',
        'spike.Notification','spike.MarketSnapshot','spike.MarketWeek',
    ),
    'reference_and_access_configuration': (
        'auth.Group','auth.Permission','contenttypes.ContentType',
        'spike.Skill','spike.AutomationRules',
    ),
}
# Explicit classification of Django's auto-created many-to-many link tables.
LINKS={
    'auth.User_groups':'account_and_membership',
    'auth.User_user_permissions':'account_and_membership',
    'auth.Group_permissions':'reference_and_access_configuration',
    'spike.Listing_skills':'shared_activity_and_content',
    'spike.Profile_skills':'personal_profile_and_preferences',
}

def inventory():
    classified={}
    for category,labels in GROUPS.items():
        for label in labels:
            if label in classified: raise ValueError('duplicate classification')
            classified[label]=category
    for label,category in LINKS.items():
        if label in classified: raise ValueError('duplicate link classification')
        classified[label]=category
    models={m._meta.label:m for m in apps.get_models(include_auto_created=True)
            if m._meta.managed and not m._meta.proxy}
    missing=set(models)-set(classified)
    obsolete=set(classified)-set(models)
    if missing or obsolete:
        raise ValueError('unclassified or obsolete schema inventory: '+','.join(sorted(missing|obsolete)))
    return [{'model':label,'table':models[label]._meta.db_table,
             'category':classified[label],'primary_key':models[label]._meta.pk.name,
             'fields':[f.name for f in models[label]._meta.local_fields]}
            for label in sorted(models)]
