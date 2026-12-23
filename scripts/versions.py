"""Resolve versões uma vez; cada job da matriz usa o mesmo work/plan.json."""
import hashlib,json,os,re,subprocess
from pathlib import Path
import prebuilt,recipes
def api(path):
    return json.loads(subprocess.check_output(['gh','api',path]))
specs=recipes.load()
plan={}
for name,r in specs.items():
    if 'prebuilt' in r or r.get('builder') in ('cli','exec'):continue
    if 'version' in r:
        plan[name]=dict(tag=r['version'],commit='',url=r.get('url','').format(v=r['version']))
        continue
    for page in range(1,6):
        tags=api(f"repos/{r['repo']}/tags?per_page=100&page={page}")
        if not tags: break
        stable=[t for t in tags if re.fullmatch(r['pattern'],t['name'])]
        if stable:
            t=max(stable,key=lambda t:tuple(map(int,re.findall(r'\d+',t['name']))))
            sha=t['commit']['sha']
            if not re.fullmatch('[0-9a-f]{40}',sha):raise ValueError(sha)
            plan[name]=dict(tag=t['name'],commit=sha)
            if 'url' in r:plan[name]['url']=r['url'].format(tag=t['name'],v=t['name'].split('-')[-1].lstrip('v'))
            break
    if name not in plan:raise RuntimeError('Sem tag estável para '+name)
ready=prebuilt.plan()
def closure(name,deps,seen):
    if name not in seen:
        seen.add(name)
        for d in deps(name):closure(d,deps,seen)
    return seen
def key(name,r):
    data=[{k:v for k,v in r.items() if k!='test'}]
    if 'prebuilt' in r:
        data+=[(n,ready[n]['version'],ready[n]['sha256']) for n in sorted(closure(name,lambda n:ready.get(n,{}).get('deps',[]),set())) if n in ready]
    elif r.get('builder')=='cli':
        files=[*sorted(Path('kpm').glob('Cargo.*')),*sorted(Path('kpm/src').glob('*.rs')),Path('catalog.der'),Path('bootstrap/bash.bashrc')]
        data+=[hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
    elif r.get('builder')=='exec':
        data+=[Path('exec/kodaq-exec.c').read_text()]
    else:
        data+=[(n,plan.get(n)) for n in sorted(closure(name,lambda n:specs[n].get('needs',[]),set()))]
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()[:16]
keys={n:key(n,r) for n,r in specs.items()}
fingerprint=hashlib.sha256(json.dumps(keys,sort_keys=True).encode()+Path('scripts/merge.py').read_bytes()).hexdigest()
Path('work').mkdir(exist_ok=True)
Path('work/plan.json').write_text(json.dumps(dict(plan=plan,prebuilt=ready,keys=keys,fingerprint=fingerprint)))
if os.getenv('GITHUB_OUTPUT'):
    repo=os.environ['GITHUB_REPOSITORY']
    releases=api('repos/'+repo+'/releases?per_page=30')
    last=next((r for r in releases if not r['draft'] and not r['prerelease'] and r['tag_name'].startswith('arm64-')),None)
    build='no' if last and fingerprint in last['body'] and os.getenv('FORCAR')!='true' else 'yes'
    # "builds" guarda o resultado de cada pacote, mesmo quando os testes falham.
    if subprocess.run(['gh','release','view','builds','-R',repo],capture_output=True).returncode:
        subprocess.run(['gh','release','create','builds','-R',repo,'--prerelease','--title','Builds guardados','--notes','Cache por pacote; não é uma publicação.'],check=True)
    have=set(subprocess.check_output(['gh','release','view','builds','-R',repo,'--json','assets','--jq','.assets[].name'],text=True).split())
    missing=[n for n,k in keys.items() if os.getenv('FORCAR')=='true' or f'{n}-{k}.tar' not in have]
    print('Precisam de build:',missing or 'nenhum')
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        print('build='+build,file=out)
        print('matrix='+json.dumps(missing),file=out)
