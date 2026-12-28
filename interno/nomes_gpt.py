# Só troca os nomes das partições 1 e 2 (ORDAX-ESP / ORDAX); tamanhos e lugares ficam iguais.
import os,struct,sys,zlib
d=os.open(sys.argv[1],os.O_RDWR)
def rd(o,n): return os.pread(d,n,o)
heads=[]
prim=rd(512,512); assert prim[:8]==b'EFI PART'
alt=struct.unpack_from('<Q',prim,32)[0]
for lba in (1,alt):
    h=bytearray(rd(lba*512,512)); assert h[:8]==b'EFI PART'
    size=struct.unpack_from('<I',h,12)[0]; crc=struct.unpack_from('<I',h,16)[0]
    t=bytearray(h[:size]); t[16:20]=b'\0'*4; assert zlib.crc32(t)==crc,'cabecalho'
    elba,=struct.unpack_from('<Q',h,72); n,es,ec=struct.unpack_from('<III',h,80)
    e=bytearray(rd(elba*512,n*es)); assert zlib.crc32(e)==ec,'tabela'
    for i,name in ((0,'ORDAX-ESP'),(1,'ORDAX')): e[i*es+56:i*es+128]=name.encode('utf-16le').ljust(72,b'\0')
    struct.pack_into('<I',h,88,zlib.crc32(e)); h[16:20]=b'\0'*4; struct.pack_into('<I',h,16,zlib.crc32(h[:size]))
    heads.append((lba,h,elba,e))
for lba,h,elba,e in heads: os.pwrite(d,e,elba*512); os.pwrite(d,h,lba*512)
os.fsync(d); print('nomes ok')
