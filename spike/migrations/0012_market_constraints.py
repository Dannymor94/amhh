from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0012_market_contract')]
    operations=[
        migrations.AddConstraint('listing',models.CheckConstraint(condition=models.Q(kind='work',intent__in=['seek_job','hire'])|models.Q(kind='freelance',intent__in=['seek_service','offer_service'])|models.Q(kind='learning',intent__in=['seek_learning','teach']),name='valid_market_intent')),
        migrations.AddConstraint('application',models.CheckConstraint(condition=models.Q(accepted=True,status='accepted')|models.Q(accepted=False,status__in=['pending','rejected','withdrawn']),name='consistent_application_state')),
        migrations.AddConstraint('agreement',models.CheckConstraint(condition=models.Q(owner_role='employer',applicant_role='jobseeker')|models.Q(owner_role='jobseeker',applicant_role='employer')|models.Q(owner_role='client',applicant_role='provider')|models.Q(owner_role='provider',applicant_role='client')|models.Q(owner_role='teacher',applicant_role='learner')|models.Q(owner_role='learner',applicant_role='teacher'),name='valid_agreement_roles')),
    ]
