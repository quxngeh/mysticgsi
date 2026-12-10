import struct,sys
src,blobf,out=sys.argv[1:4]
d=bytearray(open(src,'rb').read()); blob=open(blobf,'rb').read()
assert len(blob)<=0x16000-0x159a0 and all(b==0 for b in d[0x159a0:0x16000])
d[0x159a0:0x159a0+len(blob)]=blob
phoff=struct.unpack_from('<Q',d,0x20)[0]; hit=0
for i in range(struct.unpack_from('<H',d,0x38)[0]):
    o=phoff+i*56; t,fl,off,va=struct.unpack_from('<IIQQ',d,o)
    if t==1 and va==0x9000: n=0x159a0+len(blob)-0x9000; struct.pack_into('<QQ',d,o+32,n,n); hit+=1
    if t==1 and va==0x17000: struct.pack_into('<Q',d,o+40,0xb80); hit+=1
for o in range(0x36a0,0x36a0+0x7f8,24):
    off,info=struct.unpack_from('<QQ',d,o)
    if off==0x16658: assert info&0xffffffff==0x402; struct.pack_into('<QQq',d,o,0x16658,0x403,0x159a0); hit+=1
assert hit==3; open(out,'wb').write(d); print('patched',out)
