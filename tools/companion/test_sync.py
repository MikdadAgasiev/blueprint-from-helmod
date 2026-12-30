import tempfile,json
from pathlib import Path
from syncmods import sync,ARCHIVE
with tempfile.TemporaryDirectory() as t:
    source=Path(t)/'source'
    root=Path(t)/'worker'
    source.mkdir()
    root.mkdir()
    (source/'mod-list.json').write_text(json.dumps({'mods':[{'name':'helmod','enabled':True}]}))
    (source/'mod-settings.dat').write_bytes(b'old')
    (source/ARCHIVE).write_bytes(b'original')
    (root/ARCHIVE).write_bytes(b'worker')
    (source/'sample_1.zip').write_bytes(b'one')
    profile=sync(source,root)
    assert len(json.loads((profile/'mod-list.json').read_bytes())['mods'])==2
    assert len(json.loads((source/'mod-list.json').read_bytes())['mods'])==1
    assert (profile/'sample_1.zip').read_bytes()==b'one'
    (source/'sample_1.zip').unlink()
    (source/'sample_2.zip').write_bytes(b'two')
    (source/'mod-settings.dat').write_bytes(b'new')
    sync(source,root)
    assert not (profile/'sample_1.zip').exists()
    assert (profile/'sample_2.zip').read_bytes()==b'two'
    assert (profile/'mod-settings.dat').read_bytes()==b'new'
    assert (profile/ARCHIVE).read_bytes()==b'worker'
    assert (source/ARCHIVE).read_bytes()==b'original'
    sync(source,root)
    (profile/'sample_2.zip').write_bytes(b'local')
    assert (source/'sample_2.zip').read_bytes()==b'two'
    print('sync OK')
