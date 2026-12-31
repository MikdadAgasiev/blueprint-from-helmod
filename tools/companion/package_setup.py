from pathlib import Path
import hashlib,sys,zipfile,subprocess,os,importlib.metadata as md
src=Path(__file__).resolve().parent
repo=src.parents[1]
out=repo.parent/'.tools/bfh-worker170'
exe=out/'BFH-Worker-Setup-1.4.171-r10-en.exe'
name='blueprint-from-helmod_1.4.171.zip'
with zipfile.ZipFile(out/name) as z:
    assert not z.testzip()
    control=z.read(next(x for x in z.namelist() if x.endswith('/control.lua')))
    assert b'WORKTEST' not in control and b'external_worker.cancel' in control
with zipfile.ZipFile(out/'payload.zip','w',zipfile.ZIP_DEFLATED) as z:
    folder=out/'dist/BFH-Worker'
    for f in folder.rglob('*'):
        if not f.is_file():continue
        rel=f.relative_to(folder.parent)
        assert f.suffix.lower() in ('.lua','.exe','.pyd','.dll','.zip'),rel
        if f.suffix=='.zip':assert f.name=='base_library.zip'
        z.write(f,rel)
    z.write(out/name,name)
    z.write(repo/'LICENSE','LICENSE.txt')
    z.write(Path(sys.base_prefix)/'LICENSE.txt','licenses/python.txt')
    z.write(next(x.locate() for x in md.files('lupa') if str(x).endswith('licenses/LICENSE.txt')),'licenses/lupa.txt')
    z.write(src/'README.txt','README.txt')
hash=hashlib.sha256((out/'payload.zip').read_bytes()).hexdigest().upper()
(out/'Setup.cs').write_text((src/'Setup.cs').read_text(encoding='utf-8-sig').replace('HASH_HERE',hash),encoding='utf-8-sig')
subprocess.run([str(Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'),'/nologo','/target:winexe','/platform:x64','/resource:payload.zip,payload','/r:System.IO.Compression.dll','/r:System.Windows.Forms.dll','/r:Microsoft.CSharp.dll','/out:'+exe.name,'Setup.cs'],cwd=out,check=True)
print(exe,exe.stat().st_size)





