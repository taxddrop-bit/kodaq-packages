"""Compila UM pacote: python3 scripts/build.py NOME (dependências são montadas só localmente)."""
import concurrent.futures,hashlib,json,os,re,shutil,subprocess,sys,tarfile,zipfile,time
from pathlib import Path
import ports,prebuilt,recipes as catalog
repo=Path.cwd()
work=repo/'work'
out=repo/'out'
out.mkdir(exist_ok=True)
target=sys.argv[1]
specs=catalog.load()
needed=set()
def need(n):
    needed.add(n)
    for d in specs[n].get('needs',[]):need(d)
need(target)
recipes={n:r for n,r in specs.items() if n in needed and 'prebuilt' not in r and r.get('builder') not in ('cli','exec')}
plan=json.loads((work/'plan.json').read_text())
ndk=os.getenv('ANDROID_NDK_LATEST_HOME') or os.getenv('ANDROID_NDK_HOME')
if ndk:
    tools=Path(ndk)/'toolchains/llvm/prebuilt/linux-x86_64/bin'
    cc=str(tools/'aarch64-linux-android26-clang')
    ar=str(tools/'llvm-ar')
else:
    cc='clang'
    ar='llvm-ar'
    if not subprocess.check_output([cc,'-dumpmachine']).decode().startswith('aarch64-'):
        raise RuntimeError('Defina ANDROID_NDK_HOME')
tag='arm64-'+os.getenv('GITHUB_RUN_ID',str(int(time.time())))+'-'+os.getenv('GITHUB_RUN_ATTEMPT','1')
index=dict(packages={})
lines=[]
def publish(name,r,meta,stage):
    asset=out/(name.replace('+','x')+'-arm64.zip')
    with zipfile.ZipFile(asset,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(stage.rglob('*')):
            if f.is_file():
                info=zipfile.ZipInfo.from_file(f,str(f.relative_to(stage)))
                info.external_attr=(os.stat(f).st_mode&0xFFFF)<<16
                info.compress_type=zipfile.ZIP_DEFLATED
                z.writestr(info,f.read_bytes())
    index['packages'][name]=dict(version=meta['tag'],source=r.get('repo') or meta.get('url') or name,commit=meta['commit'],deps=r.get('deps',[]),sha256=hashlib.sha256(asset.read_bytes()).hexdigest(),file=asset.name)
    lines.append(name+' '+meta['tag']+' '+meta['commit'])
for name,r in recipes.items():
    meta=plan['plan'][name]
    print(name,meta,flush=True)
    if 'builder' in r:
        stage=ports.build(name,r,meta)
        ports.add_to_sysroot(stage)
        for a,b in r.get('alias',{}).items():shutil.copy(ports.sysroot/a,ports.sysroot/b)
        publish(name,r,meta,stage)
        continue
    archive=work/(meta['commit']+'.tar.gz')
    if not archive.exists():
        subprocess.run(['curl','--retry','3','-fsSL',f"https://codeload.github.com/{r['repo']}/tar.gz/{meta['commit']}",'-o',archive],check=True)
    src=work/(name+'-src')
    if src.exists():shutil.rmtree(src)
    src.mkdir()
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile():continue
            rel=Path(*Path(member.name).parts[1:])
            if rel.is_absolute() or '..' in rel.parts:raise ValueError(str(rel))
            dest=src/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(tar.extractfile(member).read())
            os.chmod(dest,0o755 if member.mode&0o111 else 0o644)
            os.utime(dest,(member.mtime,member.mtime))
    for old,new in r.get('prepare',{}).items():shutil.copy(src/old,src/new)
    stage=work/name
    if stage.exists():shutil.rmtree(stage)
    for folder in ['include','lib','share/licenses']:(stage/folder).mkdir(parents=True)
    flags=['-Os','-fPIC','-ffunction-sections','-fdata-sections','-I.',*r.get('flags',[])]
    for dep in r.get('deps',[]):
        if not (work/dep).is_dir():raise ValueError('Falta em needs: '+dep)
        flags.append('-I'+str(work/dep/'include'))
    files=sorted({p for g in r['files'] for p in src.glob(g) if p.name not in r.get('exclude',[])})
    def compile_one(path):
        obj=path.with_suffix('.o')
        subprocess.run([cc,*flags,'-c',str(path.relative_to(src)),'-o',obj],cwd=src,check=True)
        if obj.read_bytes()[:4]!=b'\x7fELF' or obj.read_bytes()[18:20]!=b'\xb7\0':raise ValueError('ABI incorreta')
        return obj
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        objs=list(pool.map(compile_one,files))
    if not objs:raise RuntimeError('Sem objetos')
    lib=stage/'lib'/('lib'+r['lib']+'.a')
    subprocess.run([ar,'rcsD',lib,*objs],check=True)
    if r.get('bin'):
        (stage/'bin').mkdir(parents=True,exist_ok=True)
        for bname,bsrc in r['bin'].items():
            bout=stage/'bin'/bname
            subprocess.run([cc,*flags,str(src/bsrc),str(lib),'-lm','-ldl','-Wl,-rpath,/data/data/dev.kodaq/files/usr/lib','-o',bout],cwd=src,check=True)
            if bout.read_bytes()[:4]!=b'\x7fELF' or bout.read_bytes()[18:20]!=b'\xb7\0':raise ValueError('ABI incorreta: '+bname)
            os.chmod(bout,0o755)
    for glob in r['headers']:
        headers=sorted(src.glob(glob))
        if not headers:raise ValueError(glob)
        for header in headers:shutil.copy(header,stage/'include'/header.name)
    shutil.copy(src/r['license'],stage/'share/licenses'/name)
    ports.add_to_sysroot(stage)
    publish(name,r,meta,stage)
spec=specs[target]
if 'prebuilt' in spec:
    done=set()
    def ready(name):
        if name in done or name not in plan['prebuilt']:return
        done.add(name);info=plan['prebuilt'][name]
        stage=prebuilt.build(name,info,work)
        publish(name,dict(repo='prebuilt/'+name,deps=info['deps']),dict(tag=info['version'],commit=info['sha256']),stage)
        shutil.rmtree(stage)
        for d in info['deps']:ready(d)
    ready(target)
elif spec.get('builder')=='cli':
    cli_env=dict(os.environ,CC_aarch64_linux_android=cc,AR_aarch64_linux_android=ar,CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER=cc)
    subprocess.run(['cargo','test','--manifest-path','kpm/Cargo.toml','--locked'],check=True)
    subprocess.run(['cargo','build','--manifest-path','kpm/Cargo.toml','--release','--locked','--target','aarch64-linux-android'],env=cli_env,check=True)
    cli=work/'kodaq-cli';shutil.rmtree(cli,ignore_errors=True);(cli/'bin').mkdir(parents=True);(cli/'etc').mkdir()
    shutil.copy('kpm/target/aarch64-linux-android/release/kpm',cli/'bin/kodaq');(cli/'bin/kodaq').chmod(0o755)
    shutil.copy('bootstrap/bash.bashrc',cli/'etc/bash.bashrc')
    cli_version=re.search(r'version = "([^"]+)"',Path('kpm/Cargo.toml').read_text()).group(1)
    publish('kodaq-cli',dict(repo='taxddrop-bit/kodaq-packages'),dict(tag=cli_version,commit=os.getenv('GITHUB_SHA','local')),cli)
elif spec.get('builder')=='exec':
    stage=work/'kodaq-exec';shutil.rmtree(stage,ignore_errors=True);(stage/'lib').mkdir(parents=True)
    subprocess.run([cc,'-shared','-fPIC','-O2','-Wall','-Werror','exec/kodaq-exec.c','-o',stage/'lib/libkodaq-exec.so'],check=True)
    publish('kodaq-exec',dict(repo='taxddrop-bit/kodaq-packages'),dict(tag='1.0',commit=os.getenv('GITHUB_SHA','local')),stage)
# Cada job entrega só o que foi pedido.
if 'prebuilt' not in spec:
    index['packages']={target:index['packages'][target]}
    for z in out.glob('*-arm64.zip'):
        if z.name!=index['packages'][target]['file']:z.unlink()
    lines[:]=[l for l in lines if l.startswith(target+' ')]
(out/'part.json').write_text(json.dumps(dict(target=target,packages=index['packages'],lines=lines)))
