"""Ports: compila programas do código-fonte para Android ARM64 (prefixo do Kodaq)."""
import os,shutil,subprocess,tarfile,zipfile,sys,json
from pathlib import Path
PREFIX='/data/data/dev.kodaq/files/usr'
HOST='aarch64-linux-android'
repo=Path.cwd();work=repo/'work';sysroot=work/'sysroot'
ndk=os.getenv('ANDROID_NDK_LATEST_HOME') or os.getenv('ANDROID_NDK_HOME')

def run(cmd,cwd,env):
    print('+',' '.join(map(str,cmd)),flush=True)
    subprocess.run(cmd,cwd=cwd,env=env,check=True)

def toolchain():
    if not ndk:raise RuntimeError('Ports exigem o NDK (use o GitHub Actions)')
    t=Path(ndk)/'toolchains/llvm/prebuilt/linux-x86_64/bin'
    cc=str(t/(HOST+'26-clang'))
    return t,dict(os.environ,CC=cc,CXX=cc+'++',AR=str(t/'llvm-ar'),RANLIB=str(t/'llvm-ranlib'),
        STRIP=str(t/'llvm-strip'),READELF=str(t/'llvm-readelf'),CC_FOR_BUILD='gcc -std=gnu17',
        CFLAGS='-Os -fPIC -Wno-implicit-function-declaration',CPPFLAGS=f'-I{sysroot}/include',
        LDFLAGS=f'-L{sysroot}/lib -Wl,-rpath,{PREFIX}/lib',PKG_CONFIG='/bin/false',
        ANDROID_NDK_ROOT=ndk,PATH=str(t)+':'+os.environ['PATH'])

def download(url,name):
    work.mkdir(exist_ok=True)
    dest=work/name
    if dest.exists():return dest
    urls=[url]
    if url.startswith('https://ftp.gnu.org/gnu/'):
        path=url.split('/gnu/',1)[1]
        urls=['https://mirrors.kernel.org/gnu/'+path,'https://ftpmirror.gnu.org/'+path,url]
    for u in urls:
        r=subprocess.run(['curl','--connect-timeout','20','--max-time','600','--retry','2','-fsSL',u,'-o',dest])
        if r.returncode==0:return dest
        dest.unlink(missing_ok=True)
    raise RuntimeError('Falha ao baixar '+url)

def fetch(name,r,meta):
    url=meta.get('url') or f"https://codeload.github.com/{r['repo']}/tar.gz/{meta['commit']}"
    archive=download(url,name+'.tar.gz')
    src=work/(name+'-src')
    shutil.rmtree(src,ignore_errors=True);src.mkdir()
    with tarfile.open(archive) as tar:
        for m in tar:
            if not m.isfile():continue
            rel=Path(*Path(m.name).parts[1:])
            if rel.is_absolute() or '..' in rel.parts:raise ValueError(m.name)
            d=src/rel;d.parent.mkdir(parents=True,exist_ok=True)
            d.write_bytes(tar.extractfile(m).read())
            os.chmod(d,0o755 if m.mode&0o111 else 0o644)
            os.utime(d,(m.mtime,m.mtime))
    return src

def add_to_sysroot(stage):
    for d in ['include','lib']:
        if (stage/d).is_dir():shutil.copytree(stage/d,sysroot/d,dirs_exist_ok=True,symlinks=True)

def finish(stage,tools,src,name,r):
    """Enxuga, transforma links em SYMLINKS.txt e copia a licença."""
    for d in ['share/man','share/doc','share/info']:shutil.rmtree(stage/d,ignore_errors=True)
    for f in [*stage.glob('bin/*'),*stage.rglob('*.so')]:
        if f.is_file() and not f.is_symlink() and f.read_bytes()[:4]==b'\x7fELF':
            subprocess.run([str(tools/'llvm-strip'),'--strip-unneeded',str(f)],check=True)
    links=[]
    for f in sorted(stage.rglob('*')):
        if f.is_symlink():
            links.append(os.readlink(f)+'\u2190./'+str(f.relative_to(stage)));f.unlink()
    links+=r.get('links',[])
    if links:(stage/'SYMLINKS.txt').write_text('\n'.join(links)+'\n',encoding='utf-8')
    lic=next((src/n for n in [r.get('license',''),'LICENSE','COPYING','LICENSE.txt','LICENSE.md'] if n and (src/n).is_file()),None) if src else None
    if lic:
        (stage/'share/licenses').mkdir(parents=True,exist_ok=True)
        shutil.copy(lic,stage/'share/licenses'/name)

def python_extras(root):
    ver=next(root.glob('lib/python3.*/ensurepip')).parent.name
    lib=root/'lib'/ver
    missing=[m for m in ['_ssl','_ctypes','_sqlite3','zlib','_curses'] if not list(lib.glob('lib-dynload/'+m+'.*'))]
    if missing:raise RuntimeError('Módulos ausentes: '+str(missing))
    for junk in [*root.rglob('__pycache__'),*lib.glob('test'),*lib.glob('config-*')]:shutil.rmtree(junk,ignore_errors=True)
    for a in root.glob('lib/*.a'):a.unlink()
    wheel=next(lib.glob('ensurepip/_bundled/pip-*.whl'))
    zipfile.ZipFile(wheel).extractall(lib/'site-packages')
    for n in ['pip','pip3']:
        f=root/'bin'/n
        f.write_text(f'#!{PREFIX}/bin/python3\nimport sys\nfrom pip._internal.cli.main import main\nsys.exit(main())\n')
        f.chmod(0o755)

def build(name,r,meta):
    stage=work/name
    shutil.rmtree(stage,ignore_errors=True);stage.mkdir(parents=True)
    kind=r['builder']
    if kind=='data':
        for dest,url in r['files'].items():
            (stage/dest).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy(download(url,name+'-data'),stage/dest)
        return stage
    tools,env=toolchain()
    src=fetch(name,r,meta)
    dest=work/(name+'-dest');shutil.rmtree(dest,ignore_errors=True)
    env.update({k:v.format(sysroot=sysroot,prefix=PREFIX) for k,v in r.get('env',{}).items()})
    args=[a.format(sysroot=sysroot,prefix=PREFIX) for a in r.get('args',[])]
    cwd=src
    if kind=='cmake':
        cwd=src/'_build'
        run(['cmake','-S',src,'-B',cwd,f'-DCMAKE_TOOLCHAIN_FILE={ndk}/build/cmake/android.toolchain.cmake',
            '-DANDROID_ABI=arm64-v8a','-DANDROID_PLATFORM=android-26',f'-DCMAKE_INSTALL_PREFIX={PREFIX}',
            f'-DCMAKE_PREFIX_PATH={sysroot}','-DCMAKE_BUILD_TYPE=MinSizeRel','-DCMAKE_POLICY_VERSION_MINIMUM=3.5',*args],src,env)
    elif kind=='openssl':
        for k in ['CC','CXX','AR','RANLIB','CFLAGS','CPPFLAGS','LDFLAGS']:env.pop(k,None)
        run(['./Configure','android-arm64','-D__ANDROID_API__=26',f'--prefix={PREFIX}',f'--openssldir={PREFIX}/etc/tls',
            '--libdir=lib','no-shared','no-tests','no-docs','no-module'],src,env)
    elif kind=='cpython':
        args=['--build=x86_64-linux-gnu','--with-build-python='+shutil.which('python3.14'),'--enable-shared',
            '--without-ensurepip','--disable-test-modules',*args]
        env.update(ac_cv_file__dev_ptmx='yes',ac_cv_file__dev_ptc='no')
        run(['./configure',f'--host={HOST}',f'--prefix={PREFIX}',*args],src,env)
    elif kind=='autotools':
        run(['./configure',f'--host={HOST}',f'--prefix={PREFIX}',*args],src,env)
    else:raise ValueError(kind)
    run(['make','-j4'],cwd,env)
    run(['make',*r.get('install',['install']),f'DESTDIR={dest}'],cwd,env)
    root=dest/PREFIX.lstrip('/')
    if kind=='cpython':python_extras(root)
    shutil.copytree(root,stage,symlinks=True,dirs_exist_ok=True)
    finish(stage,tools,src,name,r)
    return stage

def bootstrap(out):
    """bash com readline + ncurses, para o bootstrap do app."""
    recipes=json.loads((repo/'recipes/arm64.json').read_text())
    for n in ['ncurses','bash']:
        r=recipes[n];stage=build(n,r,dict(url=r['url'].format(v=r['version'])))
        add_to_sysroot(stage)
        for a,b in r.get('alias',{}).items():shutil.copy(sysroot/a,sysroot/b)
    out=Path(out);(out/'bin').mkdir(parents=True,exist_ok=True);(out/'etc').mkdir(exist_ok=True)
    shutil.copy(work/'bash/bin/bash',out/'bin/bash')
    shutil.copy(repo/'bootstrap/bash.bashrc',out/'etc/bash.bashrc')

if __name__=='__main__':
    if sys.argv[1:2]==['bootstrap']:bootstrap(sys.argv[2])
    else:sys.exit('Use: ports.py bootstrap PASTA')
