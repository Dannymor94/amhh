from .settings import *

# Experiment only: the baseline remains free of Q2.
INSTALLED_APPS = [*INSTALLED_APPS, 'django.contrib.auth', 'django_q']
Q_CLUSTER = {'name':'amhh-probe','orm':'default','workers':1,'timeout':10,'retry':30,'max_attempts':3,'catch_up':False,'poll':0.01}
