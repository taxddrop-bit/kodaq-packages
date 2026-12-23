"""Pacotes prontos (.deb) realocados para o prefixo do Kodaq.

A troca de caminho tem o mesmo número de bytes, por isso é segura em binários ELF.
"""
import hashlib,os,shutil,subprocess,urllib.request
from pathlib import Path
import recipes
MIRROR='https://packages.termux.dev/apt/termux-main'
OLD=b'/data/data/com.termux';NEW=b'/data/data/dev.kodaq/'
assert len(OLD)==len(NEW)
LOCAL={'python','bash'}  # fornecidos pelo próprio Kodaq

def public(name):
    """Nome do pacote como o Kodaq publica."""
    return name.replace('termux','kodaq')

def catalog():
    text=urllib.request.urlopen(MIRROR+'/dists/stable/main/binary-aarch64/Packages',timeout=120).read().decode()
    pkgs={}
    for block in text.split('\n\n'):
        d=dict(l.split(': ',1) for l in block.split('\n') if ': ' in l and l[0]!=' ')
        if d:pkgs[d['Package']]=d
    return pkgs

def plan():
    pkgs=catalog();out={}
    roots={s['prebuilt'] for s in recipes.load().values() if 'prebuilt' in s}
    provides={p.split('(')[0].strip():n for n,d in pkgs.items() for p in d.get('Provides','').split(',') if p.strip()}
    # deps: do .yml = o que o pacote usa em execução e o .deb não declara (sh, env).
    extra={s['prebuilt']:s.get('deps',[]) for s in recipes.load().values() if 'prebuilt' in s}
    def visit(name,stack):
        if public(name) in out:return
        if name not in pkgs:raise RuntimeError('Pacote inexistente: '+name)
        stack=stack|{name};deps=[]
        for group in pkgs[name].get('Depends','').split(',')+extra.get(name,[]):
            alts=[a.split('(')[0].strip().split(':')[0] for a in group.split('|') if a.strip()]
            if not alts:continue
            dep=next((a for a in alts if a in roots),alts[0])
            if dep not in LOCAL:
                if dep not in pkgs:dep=provides.get(dep,dep)
                if dep in stack:continue  # quebra ciclos
                visit(dep,stack)
            deps.append(public(dep))
        p=pkgs[name]
        out[public(name)]=dict(version=p['Version'],file=p['Filename'],sha256=p['SHA256'],deps=deps)
    for n in sorted(roots):visit(n,set())
    return out

def relocate(data):
    return data.replace(OLD,NEW)

def build(name,info,work):
    deb=work/'deb'/(info['sha256']+'.deb');deb.parent.mkdir(parents=True,exist_ok=True)
    if not deb.exists():
        subprocess.run(['curl','--connect-timeout','20','--max-time','600','--retry','3','-fsSL',MIRROR+'/'+info['file'],'-o',deb],check=True)
    if hashlib.sha256(deb.read_bytes()).hexdigest()!=info['sha256']:raise RuntimeError('SHA-256 não confere: '+name)
    raw=work/'raw';shutil.rmtree(raw,ignore_errors=True)
    subprocess.run(['dpkg-deb','-x',deb,raw],check=True)
    root=raw/'data/data/com.termux/files/usr'
    stage=work/('t-'+name);shutil.rmtree(stage,ignore_errors=True);stage.mkdir(parents=True)
    links=[]
    for f in sorted(root.rglob('*')) if root.exists() else []:
        rel=f.relative_to(root)
        out_rel=public(str(rel)) if 'kodaq' in name else str(rel)
        if f.is_symlink():
            target=relocate(os.fsencode(os.readlink(f))).decode()
            links.append((public(target) if 'kodaq' in name else target)+'\u2190./'+out_rel)
        elif f.is_file():
            if str(rel).startswith(('share/man/','share/doc/','share/info/')):continue
            if str(rel)=='etc/bash.bashrc':continue  # pertence ao kodaq-cli
            # O carregador não precisa dos testes nem dos cabeçalhos.
            if name=='kodaq-exec' and str(rel).startswith(('include/','libexec/')):continue
            dest=stage/out_rel;dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(relocate(f.read_bytes()))
            os.chmod(dest,0o755 if f.stat().st_mode&0o111 else 0o644)
    if name=='kodaq-exec' and not (stage/'lib/libkodaq-exec.so').exists():
        # No .deb original este arquivo é criado pelo script de instalação.
        src=next(p for p in [stage/'lib/libkodaq-exec-direct-ld-preload.so',stage/'lib/libkodaq-exec-ld-preload.so'] if p.exists())
        shutil.copy(src,stage/'lib/libkodaq-exec.so')
    if links:(stage/'SYMLINKS.txt').write_text('\n'.join(links)+'\n',encoding='utf-8')
    return stage
