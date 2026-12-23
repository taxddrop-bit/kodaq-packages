"""Junta os jobs em um índice; quem falhou mantém a versão da última publicação."""
import json,os,shutil,subprocess
from pathlib import Path
import recipes
out=Path('out');out.mkdir(exist_ok=True)
plan=json.loads(Path('work/plan.json').read_text())
packages={};versions={};done=set()
for name,k in plan['keys'].items():
    dest=Path('parts')/name;dest.mkdir(parents=True,exist_ok=True)
    if subprocess.run(['gh','release','download','builds','-p',f'{name}-{k}.tar','-D',str(dest),'--clobber']).returncode==0:
        subprocess.run(['tar','-xf',str(dest/f'{name}-{k}.tar'),'-C',str(dest)],check=True)
for part in sorted(Path('parts').glob('*/part.json')):
    d=json.loads(part.read_text());done.add(d['target'])
    for name,p in d['packages'].items():
        if name in packages:continue
        packages[name]=p;shutil.copy(part.parent/p['file'],out/p['file'])
        versions[name]=f"{name} {p['version']}"
failed=[n for n in recipes.load() if n not in done]
prev=Path('work/prev');prev.mkdir(parents=True,exist_ok=True)
if failed and subprocess.run(['gh','release','download','-p','index.json','-D',str(prev),'--clobber']).returncode==0:
    old=json.loads((prev/'index.json').read_text())
    for name,p in old['packages'].items():
        if name in packages:continue
        file=p.get('file') or name+'-arm64.zip'
        subprocess.run(['gh','release','download',old['tag'],'-p',file,'-D',str(out),'--clobber'],check=True)
        packages[name]=p;versions[name]=f"{name} {p['version']} (anterior)"
for n in failed:print('::warning::falhou:',n)
tag='arm64-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
# Logo oficial da própria ferramenta (devicon), convertido para PNG. Sem logo oficial, o app mostra a letra.
ICONS={'python':'python','nodejs-lts':'nodejs','npm':'npm','rust':'rust','rust-std-aarch64-linux-android':'rust','golang':'go',
    'ruby':'ruby','php':'php','perl':'perl','lua':'lua','git':'git','cmake':'cmake','bash':'bash','sqlite':'sqlite','libsqlite':'sqlite',
    'clang':'c','llvm':'llvm','libllvm':'llvm','ffmpeg':'ffmpeg','glib':'gtk'}
made={}
def logo(name,tag):
    icon=ICONS.get(name)
    if not icon:return ''
    if icon not in made:
        made[icon]=''
        for kind in ('original','original-wordmark','plain'):
            svg=Path('work')/(icon+'.svg')
            url=f'https://cdn.jsdelivr.net/gh/devicons/devicon@v2.16.0/icons/{icon}/{icon}-{kind}.svg'
            if subprocess.run(['curl','-fsSL',url,'-o',str(svg)]).returncode:continue
            if subprocess.run(['rsvg-convert','-w','96','-h','96','-a',str(svg),'-o',str(out/f'logo-{icon}.png')]).returncode==0:
                made[icon]=f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{tag}/logo-{icon}.png"
                break
    return made[icon]
# Descrição e logo vêm da origem de cada pacote; nada é escrito à mão.
specs=recipes.load()
for name,p in packages.items():
    info=plan['prebuilt'].get(name,{})
    text=info.get('description','');home=info.get('homepage','')
    repo=specs.get(name,{}).get('repo','')
    if repo:
        r=subprocess.run(['gh','api','repos/'+repo],capture_output=True,text=True)
        if not r.returncode:text=json.loads(r.stdout).get('description') or text
        home='https://github.com/'+repo
    p['logo']=logo(name,tag)
if not done:raise SystemExit('Nenhum pacote compilou')
# Sem impressão digital se algo falhou, para o próximo agendamento tentar de novo.
mark='falharam: '+' '.join(failed) if failed else plan['fingerprint']
(out/'index.json').write_text(json.dumps(dict(schema=1,abi='arm64-v8a',tag=tag,fingerprint=plan['fingerprint'],packages=packages),sort_keys=True,indent=2)+'\n')
(out/'versions.txt').write_text('\n'.join(sorted(versions.values()))+'\n\n'+mark+'\n')
