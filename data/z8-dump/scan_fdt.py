import os
import struct

D = r"C:\Users\Administrator\Desktop\linux-kernel\z8-dump"
OUT = os.path.join(D, "extracted")
os.makedirs(OUT, exist_ok=True)

FDT_MAGIC = b"\xd0\x0d\xfe\xed"
DTBO_MAGIC = b"\xd7\xb7\xab\x1e"


def scan(path, tag):
    b = open(path, "rb").read()
    print(f"\n===== {os.path.basename(path)} ({len(b)} bytes) =====")

    # DTBO 表（大端）
    i = b.find(DTBO_MAGIC)
    while i != -1:
        total = struct.unpack_from(">I", b, i + 4)[0]
        hsize, count, off, page = struct.unpack_from(">4I", b, i + 8)
        print(f"DTBO @0x{i:x}: total={total} hsize={hsize} count={count} entries_off={off} page={page}")
        base = i + (off if off >= hsize else hsize)
        for k in range(min(count, 64)):
            e = base + k * 16
            if e + 16 > len(b):
                break
            sz, doff, did, rev = struct.unpack_from(">4I", b, e)
            name = b[i + doff + 4:i + doff + 4 + 8]
            print(f"   [{k}] size={sz} off={doff} id={did} rev={rev} tag={name}")
        i = b.find(DTBO_MAGIC, i + 1)

    # 原始 FDT
    hits = []
    i = b.find(FDT_MAGIC)
    while i != -1:
        totalsize = struct.unpack_from(">I", b, i + 4)[0]
        if 1024 < totalsize < 4 * 1024 * 1024 and i + totalsize <= len(b):
            hits.append((i, totalsize))
        i = b.find(FDT_MAGIC, i + 4)
    print(f"FDT 命中 {len(hits)} 个")
    for n, (o, size) in enumerate(hits):
        fn = os.path.join(OUT, f"{tag}-{n:02d}.dtb")
        open(fn, "wb").write(b[o:o + size])
        print(f"   saved {os.path.basename(fn)} offset=0x{o:x} size={size}")
    return hits


scan(os.path.join(D, "vendor_boot.img"), "vendor_boot")
scan(os.path.join(D, "dtbo.img"), "dtbo")
