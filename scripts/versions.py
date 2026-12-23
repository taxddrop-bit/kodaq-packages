"""Resolve stable upstream tags to exact commits. No credentials in the build."""
import hashlib,json,os,re,subprocess
from pathlib import Path
def api(path):
    return json.loads(subprocess.check_output(['gh','api',path]))
recipes=json.loads(Path('recipes/arm64.json').read_text())
plan={}
for name,r in recipes.items():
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
import termux
prebuilt=termux.plan()
print(plan,flush=True)
print(len(prebuilt),'pacotes prontos do Termux',flush=True)
digest=hashlib.sha256(json.dumps([plan,prebuilt],sort_keys=True).encode())
for f in ['recipes/arm64.json','scripts/build.py','scripts/ports.py','scripts/versions.py','catalog.der','scripts/termux.py','scripts/test.py',*map(str,sorted(Path('termux').glob('*.yml'))),
    *map(str,sorted(Path('kpm/src').glob('*.rs'))),'bootstrap/bash.bashrc','.github/workflows/libraries.yml']:
    digest.update(Path(f).read_bytes())
fingerprint=digest.hexdigest()
Path('work').mkdir(exist_ok=True)
Path('work/plan.json').write_text(json.dumps(dict(plan=plan,prebuilt=prebuilt,fingerprint=fingerprint)))
if os.getenv('GITHUB_OUTPUT'):
    releases=api('repos/'+os.environ['GITHUB_REPOSITORY']+'/releases?per_page=10')
    last=next((r for r in releases if not r['draft'] and not r['prerelease']),None)
    build='no' if last and fingerprint in last['body'] else 'yes'
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:print('build='+build,file=out)
