"""Resolve versões uma vez; cada job da matriz usa o mesmo work/plan.json."""
import hashlib,json,os,re,subprocess
from pathlib import Path
import prebuilt,recipes
def api(path):
    return json.loads(subprocess.check_output(['gh','api',path]))
specs=recipes.load()
plan={}
for name,r in specs.items():
    if 'prebuilt' in r or r.get('builder')=='cli':continue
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
digest=hashlib.sha256(json.dumps([plan,ready],sort_keys=True).encode())
for f in [*sorted(Path('pacotes').glob('*.yml')),*sorted(Path('scripts').glob('*.py')),*sorted(Path('kpm/src').glob('*.rs')),
    Path('catalog.der'),Path('bootstrap/bash.bashrc'),Path('.github/workflows/libraries.yml')]:
    digest.update(f.read_bytes())
fingerprint=digest.hexdigest()
Path('work').mkdir(exist_ok=True)
Path('work/plan.json').write_text(json.dumps(dict(plan=plan,prebuilt=ready,fingerprint=fingerprint)))
if os.getenv('GITHUB_OUTPUT'):
    releases=api('repos/'+os.environ['GITHUB_REPOSITORY']+'/releases?per_page=10')
    last=next((r for r in releases if not r['draft'] and not r['prerelease'] and r['tag_name'].startswith('arm64-')),None)
    build='no' if last and fingerprint in last['body'] else 'yes'
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        print('build='+build,file=out)
        print('matrix='+json.dumps(list(specs)),file=out)
