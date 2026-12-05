"""Inventory exact runtime wheels; initial acquisition is not independent provenance proof."""
import hashlib
import json
import re
import sys
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

def canonical(name):
    return re.sub(r'[-_.]+','-',name).lower()

def read_pins(paths):
    result={}
    for path in paths:
        for line in Path(path).read_text().splitlines():
            line=line.strip()
            if not line or line.startswith('#'): continue
            match=re.fullmatch(r'([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)',line)
            if not match: raise ValueError('only exact pins permitted')
            key=canonical(match[1])
            if key in result: raise ValueError('duplicate pin')
            result[key]=match[2]
    return result

def inventory(directory,pins):
    found={}
    for wheel in sorted(Path(directory).glob('*.whl')):
        with wheel.open('rb') as stream: digest=hashlib.file_digest(stream,'sha256').hexdigest()
        with ZipFile(wheel) as archive:
            metadata=[n for n in archive.namelist() if n.endswith('.dist-info/METADATA') and n.count('/')==1]
            if len(metadata)!=1: raise ValueError('invalid wheel metadata')
            meta=BytesParser().parsebytes(archive.read(metadata[0]))
            name=canonical(meta['Name'])
            version=meta['Version']
            if name in found or pins.get(name)!=version: raise ValueError('wheel does not match exact pin')
            licenses=[{'path':n,'sha256':hashlib.sha256(archive.read(n)).hexdigest()} for n in sorted(archive.namelist()) if not n.endswith('/') and ('.dist-info/licenses/' in n or re.search(r'\.dist-info/(LICENSE|COPYING|NOTICE)[^/]*$',n,re.I))]
            component={'type':'library','name':name,'version':version,'bom-ref':f'pkg:pypi/{name}@{version}','purl':f'pkg:pypi/{name}@{version}',
                'hashes':[{'alg':'SHA-256','content':digest}],
                'properties':[{'name':'amhh:wheel','value':wheel.name},
                    {'name':'amhh:requires-dist','value':json.dumps(meta.get_all('Requires-Dist',[]))},
                    {'name':'amhh:license-expression','value':meta.get('License-Expression','')},
                    {'name':'amhh:license-metadata','value':(meta.get('License','') or '')[:1000]},
                    {'name':'amhh:license-classifiers','value':json.dumps([c for c in meta.get_all('Classifier',[]) if c.startswith('License ::')])},
                    {'name':'amhh:license-files','value':json.dumps(licenses)}]}
            found[name]=component
    if set(found)!=set(pins): raise ValueError('missing or extra wheel')
    return [found[n] for n in sorted(found)]

def main():
    if len(sys.argv)!=5: raise SystemExit('usage: wheel_inventory WHEEL_DIR CORE_PINS SERVER_PINS OUTPUT_DIR')
    directory,core,server,out=sys.argv[1:]
    pins=read_pins([core,server])
    components=inventory(directory,pins)
    out=Path(out)
    out.mkdir(exist_ok=True)
    bom={'bomFormat':'CycloneDX','specVersion':'1.6','version':1,'components':components}
    (out/'runtime-wheel-sbom.json').write_text(json.dumps(bom,indent=2)+'\n')
    lock='\n'.join(f"{c['name']}=={c['version']} --hash=sha256:{c['hashes'][0]['content']}" for c in components)+'\n'
    (out/'runtime-wheel-candidate.lock').write_text(lock)
    print('RUNTIME_WHEEL_CANDIDATE_LOCK_BEGIN')
    print(lock,end='')
    print('RUNTIME_WHEEL_CANDIDATE_LOCK_END')
    print('RUNTIME_WHEEL_SBOM_BEGIN')
    print(json.dumps(bom,separators=(',',':')))
    print('RUNTIME_WHEEL_SBOM_END')
    print(f'WHEEL_INVENTORY_PASS count={len(components)} platform=runner-specific')

if __name__=='__main__': main()
