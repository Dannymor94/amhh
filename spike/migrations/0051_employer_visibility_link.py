from django.db import migrations,models

def backfill(apps,schema_editor):
    Profile=apps.get_model('spike','Profile')
    Listing=apps.get_model('spike','Listing')
    db=schema_editor.connection.alias
    for p in Profile.objects.using(db).exclude(employer_name='').values('member_id','employer_name','discoverable').iterator():
        Profile.objects.using(db).filter(member_id=p['member_id']).update(employer_discoverable=p['discoverable'])
        Listing.objects.using(db).filter(owner_id=p['member_id'],intent='hire',company_name=p['employer_name']).update(employer_linked=True)

class Migration(migrations.Migration):
    dependencies=[('spike','0050_application_message')]
    operations=[
        migrations.AddField('profile','employer_discoverable',models.BooleanField(default=False)),
        migrations.AddField('listing','employer_linked',models.BooleanField(default=False)),
        migrations.RunPython(backfill,migrations.RunPython.noop),
    ]
