"""Compile only recipe sources, without running upstream build scripts."""
import concurrent.futures,hashlib,json,os,shutil,subprocess,tarfile,zipfile,time
from pathlib import Path
repo=Path.cwd()
work=repo/'work'
out=repo/'out'
out.mkdir(exist_ok=True)
recipes=json.loads(Path('recipes/arm64.json').read_text())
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
index=dict(schema=1,abi='arm64-v8a',tag=tag,fingerprint=plan['fingerprint'],packages={})
lines=[]
def publish(name,r,meta,stage):
    asset=out/(name+'-arm64.zip')
    with zipfile.ZipFile(asset,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(stage.rglob('*')):
            if f.is_file():
                info=zipfile.ZipInfo.from_file(f,str(f.relative_to(stage)))
                info.external_attr=(os.stat(f).st_mode&0xFFFF)<<16
                info.compress_type=zipfile.ZIP_DEFLATED
                z.writestr(info,f.read_bytes())
    index['packages'][name]=dict(version=meta['tag'],source=r['repo'],commit=meta['commit'],deps=r.get('deps',[]),sha256=hashlib.sha256(asset.read_bytes()).hexdigest())
    lines.append(name+' '+meta['tag']+' '+meta['commit'])
def build_cpython(src,stage,r):
    """CPython do zero: compila para Android ARM64 com o Python 3.14 do host."""
    if not ndk:raise RuntimeError('Python exige o NDK (use o GitHub Actions)')
    prefix='/data/data/dev.kodaq/files/usr'
    env=dict(os.environ,CC=cc,CXX=cc+'++',AR=ar,RANLIB=str(tools/'llvm-ranlib'),READELF=str(tools/'llvm-readelf'),
        LDFLAGS='-Wl,-rpath,'+prefix+'/lib',PKG_CONFIG='/bin/false',ac_cv_file__dev_ptmx='yes',ac_cv_file__dev_ptc='no')
    subprocess.run(['chmod','+x','configure','config.guess','config.sub','install-sh'],cwd=src,check=True)
    subprocess.run(['./configure','--host=aarch64-linux-android','--build=x86_64-linux-gnu',
        '--with-build-python='+shutil.which('python3.14'),'--prefix='+prefix,'--enable-shared',
        '--without-ensurepip','--disable-test-modules'],cwd=src,env=env,check=True)
    subprocess.run(['make','-j4'],cwd=src,env=env,check=True)
    dest=work/'python-dest'
    if dest.exists():shutil.rmtree(dest)
    subprocess.run(['make','install','DESTDIR='+str(dest)],cwd=src,env=env,check=True)
    root=dest/prefix.lstrip('/')
    for junk in [*root.rglob('__pycache__'),*root.glob('lib/python3.*/test')]:
        shutil.rmtree(junk,ignore_errors=True)
    for junk in [*root.glob('lib/python3.*/config-*'),*root.glob('lib/*.a')]:
        shutil.rmtree(junk) if junk.is_dir() else junk.unlink()
    for f in [*root.rglob('*.so'),*root.glob('lib/*.so.*'),*root.glob('bin/python3.??')]:
        if f.is_file() and not f.is_symlink():subprocess.run([str(tools/'llvm-strip'),'--strip-unneeded',str(f)],check=True)
    shutil.copytree(root,stage,symlinks=True)
    links=[]
    for f in sorted(stage.rglob('*')):
        if f.is_symlink():
            links.append(os.readlink(f)+'\u2190./'+str(f.relative_to(stage)))
            f.unlink()
    (stage/'SYMLINKS.txt').write_text('\n'.join(links)+'\n',encoding='utf-8')
    (stage/'share/licenses').mkdir(parents=True,exist_ok=True)
    shutil.copy(src/r['license'],stage/'share/licenses/python')
for name,r in recipes.items():
    meta=plan['plan'][name]
    print(name,meta,flush=True)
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
    if r.get('builder')=='cpython':
        if stage.exists():shutil.rmtree(stage)
        build_cpython(src,stage,r)
        publish(name,r,meta,stage)
        continue
    if stage.exists():shutil.rmtree(stage)
    for folder in ['include','lib','share/licenses']:(stage/folder).mkdir(parents=True)
    flags=['-Os','-fPIC','-ffunction-sections','-fdata-sections','-I.',*r.get('flags',[])]
    for dep in r.get('deps',[]):
        if dep not in index['packages']:raise ValueError('Ordem inválida')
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
    publish(name,r,meta,stage)
(out/'index.json').write_text(json.dumps(index,sort_keys=True,indent=2)+'\n')
(out/'versions.txt').write_text('\n'.join(lines)+'\n\n'+plan['fingerprint']+'\n')
libs=[n for n in recipes if 'lib' in recipes[n]]
# Link all libraries against the same platform as a final ABI check.
subprocess.run([cc,'scripts/smoke.c',*['-I'+str(work/n/'include') for n in libs],
    *[work/n/'lib'/('lib'+recipes[n]['lib']+'.a') for n in reversed(libs)],'-lm','-o',work/'smoke'],check=True)
