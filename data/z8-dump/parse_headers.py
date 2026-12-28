import struct
import sys
import os

D = r"C:\Users\Administrator\Desktop\linux-kernel\z8-dump"

def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]

def show_boot(path):
    b = open(path, "rb").read()
    print(f"\n=== {os.path.basename(path)}  ({len(b)} bytes) ===")
    print("magic:", b[:8])
    if b[:8] == b"ANDROID!":
        ver = u32(b, 40)
        print("header_version:", ver)
        if ver in (0, 1, 2):
            print("kernel_size:", u32(b, 8), "kernel_addr:", hex(u32(b, 12)))
            print("ramdisk_size:", u32(b, 16), "ramdisk_addr:", hex(u32(b, 20)))
            print("second_size:", u32(b, 24), "page_size:", u32(b, 36))
            print("os_version:", hex(u32(b, 44)))
            cmd = b[64:64 + 512].split(b"\x00")[0].decode("utf-8", "replace")
            print("cmdline:", cmd[:300])
        else:
            print("kernel_size:", u32(b, 8), "ramdisk_size:", u32(b, 12))
            print("os_version:", hex(u32(b, 16)), "header_size:", u32(b, 20))
            cmd = b[44:44 + 1536].split(b"\x00")[0].decode("utf-8", "replace")
            print("cmdline:", cmd[:400])
            if ver >= 4:
                print("signature_size:", u32(b, 1580))
    elif b[:8] == b"VNDRBOOT":
        ver = u32(b, 8)
        print("vendor_boot header_version:", ver)
        print("page_size:", u32(b, 12), "kernel_addr:", hex(u32(b, 16)))
        print("ramdisk_addr:", hex(u32(b, 20)))
        print("vendor_ramdisk_size:", u32(b, 24))
        cmd = b[28:28 + 2048].split(b"\x00")[0].decode("utf-8", "replace")
        print("cmdline:", cmd[:400])
        print("tags_addr:", hex(u32(b, 2076)))
        name = b[2080:2080 + 16].split(b"\x00")[0].decode("utf-8", "replace")
        print("name:", name, "header_size:", u32(b, 2096))
        print("dtb_size:", u32(b, 2100), "dtb_addr:", hex(u32(b, 2104)))
        if ver >= 4:
            print("vendor_ramdisk_table_size:", u32(b, 2108))
            print("vendor_ramdisk_table_entry_num:", u32(b, 2116))
            print("vendor_ramdisk_table_entry_size:", u32(b, 2120))
            print("bootconfig_size:", u32(b, 2124))
    else:
        print("未知 magic")

def show_dtbo(path):
    b = open(path, "rb").read()
    print(f"\n=== {os.path.basename(path)}  ({len(b)} bytes) ===")
    magic = u32(b, 0)
    print("magic:", hex(magic), "expected 0xd7b7ab1e")
    if magic == 0xD7B7AB1E:
        total, hsize, count, off, page, ver = struct.unpack_from("<6I", b, 4)
        print(f"total_size={total} header_size={hsize} entry_count={count} entries_offset={off} page_size={page} version={ver}")
        for i in range(count):
            e = off + i * (4 * 4)
            size, offset, dtb_id, rev = struct.unpack_from("<4I", b, e)
            print(f"  [{i}] size={size} offset={offset} id={dtb_id} rev={hex(rev)}")
            print("       name:", b[offset + 4: offset + 4 + 8])
        return count

for n in ["boot.img", "vendor_boot.img"]:
    p = os.path.join(D, n)
    if os.path.exists(p):
        show_boot(p)

p = os.path.join(D, "dtbo.img")
if os.path.exists(p):
    show_dtbo(p)
