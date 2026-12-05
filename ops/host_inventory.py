"""Read-only local host prerequisites; no hostnames, secrets, DB contents or network calls."""
import json,os,platform,shutil,subprocess,sys
def version(binary,args):
    if not shutil.which(binary):return None
    try:
        p=subprocess.run([binary,*args],text=True,capture_output=True,timeout=3,check=True)
        return p.stdout.splitlines()[0][:180]
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):return 'unavailable'
def main():
    memory=None
    try:
        with open('/proc/meminfo') as src:
            memory=int(next(line.split()[1] for line in src if line.startswith('MemAvailable:')))*1024
    except (OSError,StopIteration,ValueError):pass
    target=sys.argv[1] if len(sys.argv)==2 else '.'
    print(json.dumps({'os':platform.system(),'architecture':platform.machine(),'python':platform.python_version(),
        'logical_cpus':os.cpu_count(),'available_memory_bytes':memory,'free_disk_bytes':shutil.disk_usage(target).free,
        'systemd':version('systemctl',['--version']),'postgres_client':version('psql',['--version']),
        'pg_dump':version('pg_dump',['--version']),'docker_client':version('docker',['--version'])},sort_keys=True))
if __name__=='__main__':main()
