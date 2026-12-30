"""Use the normal Steam profile. Install only the matching BFH archive."""
import json,os,shutil,subprocess,ctypes,re,zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

MOD='blueprint-from-helmod'
VERSION=(1,4,171)
ARCHIVE=MOD+'_1.4.171.zip'

def prepare(mods,root):
    config=json.loads((mods/'mod-list.json').read_text(encoding='utf-8-sig'))
    active={m['name']:m.get('enabled') for m in config['mods']}
    if not active.get('helmod'):
        raise ValueError('Включите Helmod в Factorio и закройте игру.')
    if active.get(MOD) is False:
        raise ValueError('Включите Blueprint from Helmod в Factorio и закройте игру.')
    dest=mods/ARCHIVE
    for f in mods.iterdir():
        match=re.fullmatch(MOD+r'_(\d+)\.(\d+)\.(\d+)(?:\.zip)?',f.name,re.I)
        if f.name==MOD or match and (tuple(map(int,match.groups()))>VERSION or f.is_dir()):
            raise ValueError('Обнаружена более новая или распакованная версия мода. Обновите Worker. Файлы не изменены.')
    src=root/ARCHIVE
    if dest.exists() or dest.is_symlink():
        if dest.is_symlink() or dest.read_bytes()!=src.read_bytes():
            raise ValueError('Установленная версия 1.4.171 отличается от комплекта. Файлы не изменены.')
        return False
    with zipfile.ZipFile(src) as z:
        info=json.loads(z.read(ARCHIVE[:-4]+'/info.json'))
        if info['name']!=MOD or info['version']!='1.4.171' or z.testzip():
            raise ValueError('Повреждён комплект Worker.')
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
    raise ValueError('Steam РЅРµ РЅР°Р№РґРµРЅ. Р—Р°РїСѓСЃС‚РёС‚Рµ Steam Рё РїРѕРІС‚РѕСЂРёС‚Рµ РїРѕРїС‹С‚РєСѓ.')

def launch(root):
    try:
        if not (root/'bfh-install.txt').is_file():raise ValueError('Unknown installation')
        if b'factorio.exe' in subprocess.check_output(['tasklist','/FI','IMAGENAME eq factorio.exe','/NH'],creationflags=subprocess.CREATE_NO_WINDOW).lower():
            raise ValueError('РџРµСЂРµРґ Р·Р°РїСѓСЃРєРѕРј BFH Worker Р·Р°РєСЂРѕР№С‚Рµ Factorio.')
        steam=steam_path()
        prepare(Path(os.environ['APPDATA'])/'Factorio/mods',root)
        subprocess.Popen([str(root/'BFH-Worker/BFH-Worker.exe')],creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.Popen([str(steam),'-applaunch','427520','--enable-lua-udp','34198'])
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None,str(exc),'BFH Worker',16)
        raise
