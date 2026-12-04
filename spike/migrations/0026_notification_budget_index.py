from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0025_request_budget')]
    operations=[migrations.AddIndex('notification',models.Index(fields=['member','kind','created_at'],name='notif_member_kind_time'))]
