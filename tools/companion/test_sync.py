import json,os,sys,zipfile
from pathlib import Path
from unittest.mock import patch,call
from tempfile import TemporaryDirectory
from syncmods import prepare,launch,ARCHIVE,MOD
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    mods=root/'Factorio'/'mods'
    mods.mkdir(parents=True)
    (root/'bfh-install.txt').touch()
    (mods/'mod-list.json').write_text(json.dumps({'mods':[{'name':'helmod','enabled':True}]}))
    (mods/'mod-settings.dat').write_bytes(b'settings')
    (mods/'helmod_2.4.4.zip').write_bytes(b'existing')
    before={f.name:f.read_bytes() for f in mods.iterdir()}
    with zipfile.ZipFile(root/ARCHIVE,'w') as z:
        z.writestr(ARCHIVE[:-4]+'/info.json',json.dumps({'name':MOD,'version':'1.4.171'}))
    assert prepare(mods,root)
    assert not prepare(mods,root)
    with patch.dict(os.environ,APPDATA=str(root)),patch('syncmods.steam_path',return_value='Steam.exe'),patch('syncmods.subprocess.check_output',return_value=b''),patch('syncmods.subprocess.Popen') as popen:
        launch(root)
        assert popen.call_args.args[0]==['Steam.exe','-applaunch','427520','--enable-lua-udp','34198']
    assert not (root/'mods').exists()
    assert before=={f.name:f.read_bytes() for f in mods.iterdir() if f.name!=ARCHIVE}
    for path in [mods/ARCHIVE,mods/'blueprint-from-helmod_1.4.172.zip']:
        path.write_bytes(b'other')
        try:prepare(mods,root)
        except ValueError:pass
        else:raise AssertionError('unsafe overwrite')
        assert path.read_bytes()==b'other'
        (mods/ARCHIVE).write_bytes((root/ARCHIVE).read_bytes())
print('default directory tests passed')
