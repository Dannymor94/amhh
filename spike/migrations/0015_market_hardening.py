from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('spike','0014_market_snapshot')]
    operations=[
        migrations.AddField('listing','publish_nonce',models.UUIDField(null=True,blank=True)),
        migrations.AddField('listing','publish_digest',models.CharField(max_length=64,blank=True,default='')),
        migrations.AddConstraint('listing',models.CheckConstraint(condition=models.Q(kind__in=['work','freelance'],format__in=['unspecified','remote','onsite','hybrid'])|models.Q(kind='learning',format__in=['unspecified','course','mentoring']),name='valid_market_format')),
        migrations.AddConstraint('listing',models.UniqueConstraint(fields=('owner','publish_nonce'),name='one_publication_per_nonce')),
    ]
