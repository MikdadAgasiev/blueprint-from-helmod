import json,shutil,subprocess,sys,zipfile
from pathlib import Path
src=Path(__file__).resolve().parent
repo=src.parents[1]
out=repo.parent/'.tools/bfh-worker170'
out.mkdir(parents=True,exist_ok=True)
name='blueprint-from-helmod_1.4.173'
assert json.loads((repo/'info.json').read_bytes())['version']=='1.4.170'
if 'exe' in sys.argv:
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--name','BFH-Worker','--hidden-import','lupa.luajit21',str(src/'worker.py')],cwd=out,check=True)
    lib=out/'dist/BFH-Worker/_internal'
    for f in [*repo.glob('*.lua'),src/'shim.lua',src/'field.lua']:shutil.copy2(f,lib)
    sys.exit()
test='test' in sys.argv
target=repo.parent/'.tools/vze167/mods' if test else out
with zipfile.ZipFile(target/(name+'.zip'),'w',zipfile.ZIP_DEFLATED) as z:
    for x in json.load(open(repo/'tools/package-files.json')):
        d=(repo/x).read_bytes()
        if x=='info.json':
            info=json.loads(d)
            info['version']='1.4.173'
            d=json.dumps(info,indent=2).encode()
        if x=='changelog.txt':
            d=(b'-'*99+b'\nVersion: 1.4.173\nDate: 2027-01-01\n  Features:\n    - Added optional blueprint width and height limits on the Connections tab.\n'+b'-'*99+b'\nVersion: 1.4.172\nDate: 2027-01-01\n  Changes:\n    - Added host-side BFH Worker calculations for multiplayer games.\n'+b'-'*99+b'\nVersion: 1.4.171\nDate: 2026-12-30\n  Changes:\n    - Added optional BFH Worker support in the standard Factorio mod directory.\n')+d
        if x=='control.lua':
            d=d.replace(b'\r\n',b'\n').replace(b'  if job.inventory then\n    if job.description_request',b'  if external_worker.advance(job) then return end\n  if job.inventory then\n    if job.description_request')
            d=d.replace(b'local function discard_generation()',b'local function discard_generation()\n  external_worker.cancel(storage.bfh_generation)')
            d=d.replace(b'  search_choice.style.width=300',b'  search_choice.style.width=300\n  external_worker.thread_row(pages.generation,s.worker_threads)')
            d=d.replace(b"  local search_choice=get_dd(f,'bfh_layout_search')",b"  external_worker.save_threads(get_dd(f,'bfh_worker_threads'),s)\n  local search_choice=get_dd(f,'bfh_layout_search')")
            assert d.count(b'external_worker.thread_row')==d.count(b'external_worker.save_threads')==1
            assert b'.advance(job)'  in d and b'external_worker.cancel' in d
            d=b'local external_worker=require("external")\n'+d
            if test:
                smoke=(repo.parent/'.tools/vze167/smoke.lua').read_bytes()
                d+=b'\n'+(src/'live.lua').read_bytes().replace(b'--DATA',next(x for x in smoke.splitlines() if b'local data=helpers.json_to_table' in x))
                space=(repo.parent/'.tools/bfh143-orbit/script-output/144-input.json').read_bytes()
                d=d.replace(b'--SPACE',b'local data=helpers.json_to_table([==['+space+b']==])')
        if x in ('locale/en/locale.cfg','locale/ru/locale.cfg'):
            d+=b'\n'+(src/(x.split('/')[1]+'.cfg')).read_bytes()
        z.writestr(name+'/'+x,d)
    for x in ['external.lua','snapshot.lua']:z.write(src/x,name+'/'+x)



