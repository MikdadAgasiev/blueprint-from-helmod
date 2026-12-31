"""Parallel compression of independent deflate blocks in one zlib stream."""
import base64
import json
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor

def block(part,last):
    encoder=zlib.compressobj(1,zlib.DEFLATED,-15)
    return encoder.compress(part)+encoder.flush(zlib.Z_FINISH if last else zlib.Z_FULL_FLUSH)

def encode(result):
    raw=json.dumps(result,separators=(',',':'),allow_nan=False).encode()
    if len(raw)<512*1024:
        return base64.b64encode(zlib.compress(raw,1))
    mid=len(raw)//2
    with ThreadPoolExecutor(1) as pool:
        first=pool.submit(block,raw[:mid],False)
        second=block(raw[mid:],True)
        checksum=struct.pack('>I',zlib.adler32(raw))
        return base64.b64encode(b'\x78\x01'+first.result()+second+checksum)
