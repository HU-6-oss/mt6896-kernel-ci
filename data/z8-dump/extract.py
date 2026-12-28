import os
import struct
import sys

D = r"C:\Users\Administrator\Desktop\linux-kernel\z8-dump"
OUT = os.path.join(D, "extracted")
os.makedirs(OUT, exist_ok=True)


def align(x, a=4096):
    return (x + a - 1) // a * a


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


# --- 1. dtbo 头部到底是啥 ---
p = os.path.join(D, "dtbo.img")
b = open(p, "rb").read()
print("dtbo.img 前 64 字节:")
print(" ".join(f"{x:02x}" for x in b[:64]))
print("前 64 字节可打印:", "".join(chr(x) if 32 <= x < 127 else "." for x in b[:64]))

# 按大端再试一次 DTBO 头
try:
    be = struct.unpack_from(">I", b, 0)[0]
    print("BE magic:", hex(be))
    if be == 0xD7B7AB1E:
        total, hsize, count, off, page, ver = struct.unpack_from(">6I", b, 4)
        print(f"BE: total={total} hsize={hsize} count={count} off={off} page={page} ver={ver}")
except Exception as e:
    print("BE parse err", e)

# --- 2. 从 vendor_boot 里抠 dtb ---
vb = os.path.join(D, "vendor_boot.img")
b = open(vb, "rb").read()
page = u32(b, 12)
hsize = u32(b, 2096)
vrd_size = u32(b, 24)
dtb_size = u32(b, 2100)
off = align(hsize, page) + align(vrd_size, page)
dtb = b[off:off + dtb_size]
print(f"\nvendor_boot: page={page} hdr={hsize} ramdisk={vrd_size} dtb_size={dtb_size} dtb_off={off}")
print("dtb magic:", hex(struct.unpack_from(">I", dtb, 0)[0]), "(0xd00dfeed 正确)")
if struct.unpack_from(">I", dtb, 0)[0] == 0xD00DFEED:
    open(os.path.join(OUT, "vendor.dtb"), "wb").write(dtb)
    print("已保存 extracted/vendor.dtb")

# --- 3. 抠 vendor_ramdisk ---
vr_off = align(hsize, page)
vrd = b[vr_off:vr_off + vrd_size]
if vrd[:2] == b"\x1f\x8b":
    open(os.path.join(OUT, "vendor_ramdisk.gz"), "wb").write(vrd)
    print("vendor_ramdisk 是 gzip，已保存")
elif vrd[:4] == b"\x28\xb5\x2f\xfd":
    open(os.path.join(OUT, "vendor_ramdisk.zst"), "wb").write(vrd)
    print("vendor_ramdisk 是 zstd，已保存")
else:
    print("vendor_ramdisk 头部:", vrd[:8].hex())

# --- 4. boot.img 抠 kernel ---
bp = os.path.join(D, "boot.img")
b = open(bp, "rb").read()
hsize = u32(b, 20)
ksize = u32(b, 8)
rsize = u32(b, 12)
koff = align(hsize, 4096)
kernel = b[koff:koff + ksize]
kind = "gzip" if kernel[:2] == b"\x1f\x8b" else ("zstd" if kernel[:4] == b"\x28\xb5\x2f\xfd" else kernel[:4].hex())
print(f"\nboot.img: hdr={hsize} kernel={ksize} @ {koff} ({kind}) ramdisk={rsize}")
open(os.path.join(OUT, "kernel.bin"), "wb").write(kernel)
ro = koff + align(ksize, 4096)
open(os.path.join(OUT, "boot_ramdisk"), "wb").write(b[ro:ro + rsize])
print("已保存 extracted/kernel.bin 和 boot_ramdisk")
