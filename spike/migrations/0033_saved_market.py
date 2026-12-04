from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[('spike','0032_admin_handover')]
    operations=[
        migrations.CreateModel(name='FavoriteListing',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('listing',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='spike.listing')),
        ]),
        migrations.AddConstraint('favoritelisting',models.UniqueConstraint(fields=('member','listing'),name='one_favorite_listing')),
        migrations.CreateModel(name='SavedSearch',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('query',models.CharField(max_length=120,blank=True,default='')),
            ('kind',models.CharField(max_length=16,default='all')),
            ('side',models.CharField(max_length=16,default='all')),
            ('format',models.CharField(max_length=16,default='all')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ]),
        migrations.AddConstraint('savedsearch',models.UniqueConstraint(fields=('member','query','kind','side','format'),name='one_saved_search')),
    ]
