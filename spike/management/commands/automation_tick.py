import json
from time import sleep
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.db import close_old_connections
from spike.worker import run_tick, health

class Command(BaseCommand):
    help = 'Run bounded synthetic automation; default one tick, --watch for repeated ticks'

    def add_arguments(self, parser):
        parser.add_argument('--limit',type=int,default=50)
        parser.add_argument('--watch',action='store_true')
        parser.add_argument('--interval',type=int,default=5)
        parser.add_argument('--health-only',action='store_true')

    def handle(self, *args, **opts):
        if not 1 <= opts['limit'] <= 500 or not 1 <= opts['interval'] <= 3600:
            raise CommandError('invalid limit or interval')
        if opts['health_only']:
            result = health(timezone.now())
            self.stdout.write(json.dumps(result))
            if result['attention']:
                raise CommandError('automation attention required')
            return
        while True:
            close_old_connections()
            try:
                result = run_tick(limit=opts['limit'])
            finally:
                close_old_connections()
            self.stdout.write(json.dumps(result))
            if not opts['watch']:
                return
            sleep(opts['interval'])
