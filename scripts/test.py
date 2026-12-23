"""Instala os ZIPs publicáveis e roda o teste de cada pacotes/*.yml num Android ARM64 (sistema AOSP)."""
import json,os,shutil,subprocess,sys,zipfile
from pathlib import Path
import recipes
PREFIX='/data/data/dev.kodaq/files/usr'
out=Path('out');root=Path('work/testroot').resolve();usr=root/'usr';cases=root/'tests'
shutil.rmtree(root,ignore_errors=True);usr.mkdir(parents=True);cases.mkdir()
index=json.loads((out/'index.json').read_text())
for name,p in index['packages'].items():
    with zipfile.ZipFile(out/(p.get('file') or name+'-arm64.zip')) as z:
        for i in z.infolist():
            if i.filename=='SYMLINKS.txt':continue
            d=usr/i.filename
            if d.is_symlink():d.unlink()
            z.extract(i,usr);os.chmod(d,(i.external_attr>>16)&0o777 or 0o644)
        if 'SYMLINKS.txt' in z.namelist():
            for line in z.read('SYMLINKS.txt').decode().splitlines():
                target,link=line.split('\u2190');d=usr/link[2:];d.parent.mkdir(parents=True,exist_ok=True)
                if d.is_symlink() or d.is_file():d.unlink()
                if not d.exists():os.symlink(target,d)
env=f'''export PREFIX={PREFIX} PATH={PREFIX}/bin:/system/bin LD_LIBRARY_PATH={PREFIX}/lib TMPDIR={PREFIX}/tmp HOME={PREFIX}/tmp/home
mkdir -p "$HOME"
. {PREFIX}/etc/bash.bashrc
'''
all_=['set -u','fail=0']
specs={n:r for n,r in recipes.load().items() if 'test' in r and n in index['packages']}
for name,s in specs.items():
    (cases/(name+'.sh')).write_text(env+f'exec {PREFIX}/bin/bash /tests/{name}.body\n')
    (cases/(name+'.body')).write_text('set -e\nd="$TMPDIR/t-'+name+'"; rm -rf "$d"; mkdir -p "$d"; cd "$d"\n'+s['test'])
    all_.append(f'if {PREFIX}/bin/bash /tests/{name}.sh; then echo "OK {name}"; else echo "::error::teste falhou: {name}"; fail=1; fi')
(cases/'all.sh').write_text('\n'.join(all_+['exit $fail'])+'\n')
(usr/'tmp').mkdir(exist_ok=True)
subprocess.run(['sudo','chown','-R','1000:1000',str(usr)],check=True)
# O contêiner não resolve DNS: os wheels Android são baixados aqui e instalados offline lá.
import shutil,sys
(cases/'kodaq-py').mkdir(exist_ok=True)
shutil.copy('bootstrap/sitecustomize.py',cases/'kodaq-py')
# Só no teste: o contêiner não tem ro.build.version.sdk, o Python lê API 0 e o pip
# recusa todo wheel Android. No celular a propriedade existe.
with open(cases/'kodaq-py/sitecustomize.py','a') as f:
    f.write('''
import platform
_android_ver=platform.android_ver
def _android_ver_teste(*a,**k):
    r=_android_ver(*a,**k)
    return r if r.api_level>=26 else r._replace(api_level=26)
platform.android_ver=_android_ver_teste
''')
subprocess.run([sys.executable,'-m','pip','download','-q','-d',str(cases/'wheels'),'--only-binary=:all:',
    '--platform','android_24_arm64_v8a','--platform','android_21_arm64_v8a','--python-version','3.14','--implementation','cp','--abi','cp314',
    '--extra-index-url','https://pypi.flet.dev','flask','requests','numpy','scipy','pillow','soundfile','pandas','matplotlib'],check=True)
subprocess.run(['bash','scripts/android-rootfs.sh'],check=True)
run=subprocess.Popen(['docker','run','--rm','--user','1000:1000','-w',f'{PREFIX}/tmp','-v',f'{usr}:{PREFIX}','-v',f'{cases}:/tests',
    'kodaq-android',f'{PREFIX}/bin/bash','/tests/all.sh'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace')
failed=[]
for line in run.stdout:
    if '/linkerconfig/ld.config.txt' in line or 'getcwd: cannot access' in line:continue
    if 'teste falhou: ' in line:failed.append(line.split('teste falhou: ')[1].strip())
    print(line,end='',flush=True)
if run.wait():sys.exit('Falharam: '+(' '.join(failed) or 'o contêiner não rodou'))
