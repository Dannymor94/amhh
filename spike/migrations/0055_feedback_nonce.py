from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0054_support_reply')]
    operations=[
        migrations.AddField(model_name='supportticket',name='submit_nonce',field=models.UUIDField(null=True,blank=True)),
        migrations.AddConstraint(model_name='supportticket',constraint=models.UniqueConstraint(fields=('author','submit_nonce'),name='one_feedback_submission')),
    ]
