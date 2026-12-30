"""Build a private mod profile before launching Factorio. Never write into source."""
import json, os, shutil, subprocess, time, ctypes
from pathlib import Path
from tempfile import TemporaryDirectory

ARCHIVE='blueprint-from-helmod_1.4.170.zip'
def sync(source,root):
    source,root=source.resolve(),root.resolve()
    target=root/'mods'
    if target.is_symlink() or target.is_junction() or source==target.resolve() or source in target.resolve().parents:
        raise ValueError('Unsafe profile path')
    if not (source/'mod-list.json').is_file():
        raise ValueError('Запустите Factorio через Steam и включите мод Helmod версии 2.3.6 или новее.')
    config=json.loads((source/'mod-list.json').read_text(encoding='utf-8-sig'))
    if not any(m['name']=='helmod' and m.get('enabled') for m in config['mods']):
        raise ValueError('Включите Helmod версии 2.3.6 или новее в основной игре и закройте Factorio.')
    config['mods']=[m for m in config['mods'] if m['name']!='blueprint-from-helmod']
    config['mods'].append({'name':'blueprint-from-helmod','enabled':True})
    files={}
    for f in source.iterdir():
        if f.name.startswith('blueprint-from-helmod_') or f.name=='blueprint-from-helmod':continue
        if f.is_file() and (f.suffix.lower()=='.zip' or f.name in ('mod-list.json','mod-settings.dat')):
            files[f.name]=f
        elif f.is_dir() and (f/'info.json').is_file():files[f.name]=f
    files[ARCHIVE]=root/ARCHIVE
    with TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)/'mods'
        stage.mkdir()
        for name,f in files.items():
            dest=stage/name
            if f.is_dir():
                shutil.copytree(f,dest)
            else:
                old=target/name
                if f.suffix=='.zip' and name!=ARCHIVE and old.is_file() and not old.is_symlink() and (old.stat().st_size,old.stat().st_mtime_ns)==(f.stat().st_size,f.stat().st_mtime_ns):
                    try:os.link(old,dest);continue
                    except OSError:pass
                shutil.copy2(f,dest)
        (stage/'mod-list.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
        backup=root/'previous-mods'
        if backup.exists():
            if backup.is_junction() or backup.is_symlink() or not (backup/'.worker-profile').is_file():
                raise ValueError('Unknown backup directory')
            shutil.rmtree(backup)
        (stage/'.worker-profile').touch()
        if target.exists():
            if (target/'.worker-profile').is_file():target.rename(backup)
            else:
                backup=root/f'initial-mods-{time.time_ns()}'
                target.rename(backup)
        try:stage.rename(target)
        except Exception:
            if backup.exists():backup.rename(target)
            raise
    return target

def steam_path():
    import winreg
    for hive,key,value in [(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam','SteamExe'),
                           (winreg.HKEY_LOCAL_MACHINE,r'Software\WOW6432Node\Valve\Steam','InstallPath')]:
        try:
            with winreg.OpenKey(hive,key) as handle:
                candidate=Path(winreg.QueryValueEx(handle,value)[0])
            if value=='InstallPath':candidate=candidate/'steam.exe'
            if candidate.is_file() and candidate.name.lower()=='steam.exe':return candidate
        except OSError:pass
    candidate=Path(os.environ['ProgramFiles(x86)'])/'Steam/steam.exe'
    if candidate.is_file():return candidate
    raise ValueError('Steam не найден. Запустите Steam и повторите попытку.')

def launch(root):
    try:
        if not (root/'bfh-install.txt').is_file():raise ValueError('Unknown installation')
        if b'factorio.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq factorio.exe','/NH'],creationflags=subprocess.CREATE_NO_WINDOW).lower():
            raise ValueError('Перед запуском BFH Worker закройте Factorio.')
        mods=sync(Path(os.environ['APPDATA'])/'Factorio/mods',root)
        steam=steam_path()
        subprocess.Popen([str(root/'BFH-Worker/BFH-Worker.exe')],creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.Popen([str(steam),'-applaunch','427520','--enable-lua-udp','34198','--mod-directory',str(mods)])
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None,str(exc),'BFH Worker',16)
        raise
