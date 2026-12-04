"""Offline single-request synthetic staging maintenance. No public execution route."""
import argparse
import json
import os
import sys

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['plan','apply'])
    parser.add_argument('request_id',type=int)
    parser.add_argument('--confirm')
    args=parser.parse_args()
    if not 1<=args.request_id<=9223372036854775807 or (args.action=='apply')!=bool(args.confirm):
        raise ValueError('invalid confirmation arguments')
    if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.shared_stage_settings' or os.getenv('AMHH_SHARED_STAGE')!='synthetic-only' or os.getenv('AMHH_PRIVACY_MAINTENANCE')!='synthetic-only':
        raise RuntimeError('explicit isolated synthetic maintenance required')
    import django
    django.setup()
    from django.db import connection
    from spike.privacy_minimize import _minimize
    connection.ensure_connection()  # actual DB/user/ACL guard
    try:
        result=_minimize(args.request_id,args.confirm)
        print(json.dumps(result,sort_keys=True))
    finally: connection.close()

if __name__=='__main__':
    try: main()
    except Exception:
        print('PRIVACY_STAGE_OPERATION_REFUSED',file=sys.stderr)
        sys.exit(1)
