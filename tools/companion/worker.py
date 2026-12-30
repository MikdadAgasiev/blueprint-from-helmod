"""Single-user loopback companion for Blueprint from Helmod 1.4.171."""
import json, os, re, secrets, socket, sys, time, traceback
import subprocess
from pathlib import Path
from engine import compute, ROOT
from packing import encode

folder=(Path(sys.argv[1]) if len(sys.argv)>1 and sys.argv[1]!='--sync' else Path(os.environ["APPDATA"])/"Factorio/script-output").resolve()
folder.mkdir(exist_ok=True,parents=True)
if sys.argv[1:]==['--sync']:
    from syncmods import launch
    launch(Path(sys.executable).parent.parent)
    sys.exit()
os.chdir(ROOT)
def log(msg):
    with (folder/'bfh-worker.log').open('a',encoding='utf8') as out:
        print(time.strftime('%Y-%m-%d %H:%M:%S'),msg,file=out)

def work(key):
    global phase
    start=time.monotonic()
    def update(value):
        global phase
        phase=value
    try:
        job=json.loads(path.read_bytes(),parse_int=float)
        if job['token']!=key: raise ValueError('stale request')

        result=compute(path,update,job)
        with path.with_suffix('.log').open(encoding='utf8') as report:
            for line in report:
                if not line.startswith(('limit=',"('normal'", "('thorough'")):break
                log(line.strip())
        data=encode(result)
        log(f"{len(result['entities'])} entities in {time.monotonic()-start:.3f}s, {len(data)} bytes")
        return data
    except Exception:
        log(traceback.format_exc())
        return []

path=folder/'bfh-request.json'
output=folder/'bfh-result.bin'
if len(sys.argv)==4 and sys.argv[2]=='--job':
    chunks=work(sys.argv[3])
    if not chunks:sys.exit(1)
    output.write_bytes(chunks)
    sys.exit()

def stop(child):
    if child and child.poll() is None:
        child.kill()
        child.wait()
        log(f'Cancelled PID {child.pid}')

with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
    try:sock.bind(('127.0.0.1',41561))
    except OSError:sys.exit(1)
    sock.settimeout(1)
    log('Ready 1.4.171')
    token=remote_id=child=chunks=None
    last=time.monotonic()
    try:
        while time.monotonic()-last<3600:
            if child and child.poll() is None and time.monotonic()-last>60:
                stop(child)
            try: raw,addr=sock.recvfrom(256)
            except (socket.timeout,ConnectionResetError):continue
            if addr!=('127.0.0.1',34198):continue
            query=raw.decode('ascii','ignore')
            if re.fullmatch(r'BFH171:H:[0-9-]+',query):
                if remote_id!=query or child:
                    if child and child.poll() is None:continue
                    token=secrets.token_hex(16)
                    remote_id=query
                    child=chunks=None
                reply=(query+':'+token).encode()
            elif token and query==token+':cancel':
                stop(child)
                token=remote_id=child=chunks=None
                continue
            elif token and re.fullmatch(token+r':[0-9]{1,4}',query):
                last=time.monotonic()
                if child is None:
                    args=[sys.executable]
                    if not getattr(sys,'frozen',False):args.append(str(Path(__file__).resolve()))
                    child=subprocess.Popen(args+[str(folder),'--job',token],creationflags=subprocess.CREATE_NO_WINDOW)
                    log(f'Started PID {child.pid}')
                prefix=token.encode()+b':'
                if child.poll() is None:reply=prefix+b'wait:working'
                elif child.returncode!=0:reply=prefix+b'error'
                else:
                    if chunks is None:
                        data=output.read_bytes()
                        chunks=[data[i:i+48000] for i in range(0,len(data),48000)]
                        output.unlink(missing_ok=True)
                    i=int(query.split(':')[1])
                    reply=prefix+b'error' if not 1<=i<=len(chunks)<=1024 else prefix+f'{i}:{len(chunks)}:'.encode()+chunks[i-1]
            else:continue
            sock.sendto(reply,addr)
    finally:stop(child)
