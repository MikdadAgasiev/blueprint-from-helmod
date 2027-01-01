"""Use the normal Steam profile. Install only the matching BFH archive."""
import json,os,shutil,subprocess,ctypes,re,zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

MOD='blueprint-from-helmod'
VERSION=(1,4,172)
ARCHIVE=MOD+'_1.4.172.zip'

def prepare(mods,root):
    path=mods/'mod-list.json'
    if not path.is_file():
        raise ValueError(f'Run Factorio through Steam and enable Helmod. Missing: {path}')
    original=path.read_bytes()
    config=json.loads(original.decode('utf-8-sig'))
    active={m['name']:m.get('enabled') for m in config['mods']}
    if not active.get('helmod'):
        raise ValueError(f'Enable Helmod in Factorio and close the game. Checked: {path}')
    disabled=active.get(MOD) is False
    if disabled:
        action='Enable the installed mod' if (mods/ARCHIVE).exists() else 'Install and enable the bundled version'
        prompt=(f'Blueprint from Helmod is marked as disabled in:\n{path}\n\n'
                f'{action} for normal Steam launches too? Choose No if you use another mods folder.')
        if ctypes.windll.user32.MessageBoxW(None,prompt,'BFH Worker',0x124)!=6:
            return None
    added=ensure_archive(mods,root)
    if disabled:
        for entry in config['mods']:
            if entry['name']==MOD:
                entry['enabled']=True
        with TemporaryDirectory(dir=mods) as tmp:
            staged=Path(tmp)/'mod-list.json'
            staged.write_text(json.dumps(config,indent=2),encoding='utf8')
            if path.is_symlink() or path.read_bytes()!=original:
                raise ValueError('The mod list changed. Check Factorio settings and try again.')
            staged.replace(path)
    return added

def ensure_archive(mods,root):
    dest=mods/ARCHIVE
    for f in mods.iterdir():
        match=re.fullmatch(MOD+r'_(\d+)\.(\d+)\.(\d+)(?:\.zip)?',f.name,re.I)
        if f.name==MOD or match and (tuple(map(int,match.groups()))>VERSION or f.is_dir()):
            raise ValueError("A newer or unpacked mod is present. Update Worker.")
    src=root/ARCHIVE
    if dest.exists() or dest.is_symlink():
        if dest.is_symlink() or dest.read_bytes()!=src.read_bytes():
            raise ValueError("The installed archive differs from this bundle. No files were changed.")
        return False
    with zipfile.ZipFile(src) as z:
        info=json.loads(z.read(ARCHIVE[:-4]+'/info.json'))
        if info['name']!=MOD or info['version']!='1.4.172' or z.testzip():
            raise ValueError("The Worker package is damaged.")
    # Same-volume rename on Windows fails if another instance installed first.
    with TemporaryDirectory(dir=mods) as tmp:
        staged=Path(tmp)/'mod.tmp'
        shutil.copyfile(src,staged)
        staged.rename(dest)
    return True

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
    raise ValueError("Steam was not found. Start Steam and try again.")

def launch(root):
    try:
        if not (root/'bfh-install.txt').is_file():raise ValueError('Unknown installation')
        if b'factorio.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq factorio.exe','/NH'],creationflags=subprocess.CREATE_NO_WINDOW).lower():
            raise ValueError("Close Factorio before starting BFH Worker.")
        steam=steam_path()
        if prepare(Path(os.environ['APPDATA'])/'Factorio/mods',root) is None:
            return
        subprocess.Popen([str(root/'BFH-Worker/BFH-Worker.exe')],creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.Popen([str(steam),'-applaunch','427520','--enable-lua-udp','34198'])
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None,str(exc),'BFH Worker',16)
        raise SystemExit(1) from None
