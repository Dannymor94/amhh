from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [('spike','0001_initial')]
    operations = [
        migrations.AddField(model_name='listing',name='title',field=models.CharField(blank=True,default='',max_length=120)),
        migrations.AddField(model_name='listing',name='description',field=models.TextField(blank=True,default='')),
        migrations.AddField(model_name='agreement',name='terms',field=models.TextField(blank=True,default='')),
        migrations.AddField(model_name='confirmation',name='evidence',field=models.CharField(default='accepted',max_length=32)),
        migrations.CreateModel(name='TermsRevision',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('revision',models.PositiveIntegerField()),('text',models.TextField()),
            ('status',models.CharField(default='pending',max_length=16)),
            ('agreement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.agreement')),
            ('proposed_by',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ],options={'constraints':[models.UniqueConstraint(fields=('agreement','revision'),name='one_terms_revision')]}),
        migrations.CreateModel(name='TermsApproval',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('proposal',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.termsrevision')),
            ('member',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
        ],options={'constraints':[models.UniqueConstraint(fields=('proposal','member'),name='one_terms_approval')]}),
        migrations.CreateModel(name='Skill',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('name',models.CharField(max_length=120,unique=True)),
        ]),
        migrations.CreateModel(name='Profile',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('member',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,to='spike.member')),
            ('headline',models.CharField(max_length=120)),('summary',models.TextField(blank=True,default='')),
            ('discoverable',models.BooleanField(default=False)),
            ('skills',models.ManyToManyField(blank=True,to='spike.skill')),
        ]),
    ]
