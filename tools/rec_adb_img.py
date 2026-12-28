#!/usr/bin/env python3
"""把官方 recovery 根（在 vendor_boot 的 vendor ramdisk 里）改成"带 adb"。

为什么这样做：
  - 官方 recovery 根**不在 boot.img**：boot.img 的 ramdisk 只有 13 个条目
    （init / prop.default / lib/modules / dev / proc / sys / metadata …），没有 init.rc，
    也没有 /system/bin/recovery。
  - recovery 根在 **vendor_boot** 的 vendor ramdisk（1458 条目 / 223 MB），里面才有
    system/bin/recovery、system/etc/init/hw/init.rc、recovery.fstab、init.recovery.*.rc。
  - init 判"进 recovery"的判据是 `access("/system/bin/recovery")` 存在
    （system/bin/init 里就带这个字符串），所以把 recovery 根装进 boot.img 的 ramdisk，
    内核起来就会走 recovery 模式，**不需要写 vendor_boot**。

为什么原厂 recovery 没 adb（设计如此，不是故障）：
  - 它自己的 prop.default 是 ro.debuggable=0、ro.adb.secure=1、persist.sys.usb.config=none；
  - recovery 的 init.rc 里 `service adbd ... disabled`，唯一启动路径是
        on fs && property:ro.debuggable=1  ->  setprop sys.usb.config adb
        on property:sys.usb.config=adb     ->  start adbd
  - 所以量产 rec 只有侧载（sys.usb.config=sideload）时才有 adb。

改动（最小、可逆、单变量）：
  1. prop.default: ro.adb.secure=1 -> 0 ；ro.debuggable=0 -> 1   （两处等长替换）
  2. 两种产物：
     --inplace-vendor  产出改好的 vendor_boot.img：只在原 ramdisk 区域原地替换，
                       头部 / dtb 区一个字节都不动，文件尺寸与原 dump 相同。
                       必须配 --keep-modules（rec 需要 lib/modules）。
     默认              产出 boot.img：ramdisk=这份 recovery 根，kernel 沿用 --base，
                       默认丢弃 lib/modules 好塞进 boot 分区。
  3. ramdisk 一律用 lz4 legacy 打包，block 8 MiB / level 12
     （原厂就是 27×8 MiB 块；level 9 会涨到 89.06 MB，原地装不下）。

用法：
    python tools/rec_adb_img.py --vendor-boot z8-dump/vendor_boot.img \\
        --base z8-dump/boot_stock_trim.img --out .work/boot_rec_adb.img
    python tools/rec_adb_img.py --vendor-boot z8-dump/vendor_boot.img \\
        --base z8-dump/boot_stock_trim.img --out .work/vendor_boot_rec_adb.img \\
        --keep-modules --inplace-vendor

输出末尾自检：重新解析产物、解压 ramdisk、打印改过的两行与关键条目。
"""

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from boot_ramdisk import align, cpio_build, cpio_entries, decompress, parse

PAGE = 4096
LZ4_LEGACY_MAGIC = bytes([0x02, 0x21, 0x4C, 0x18])
LZ4_END = bytes([0xFF, 0xFF, 0xFF, 0xFF])


def compress_lz4_legacy(data, step=8 << 20, level=12):
    """lz4 legacy：magic + 每块[u32 长度][块] + FFFFFFFF。

    block 固定 8 MiB、level 12 —— 原厂 vendor ramdisk 就是 27 个 8 MiB 块；
    实测 level 9 得到 89.06 MB（原地放不下），level 12 是 88.72 MB 刚好塞进原区域。
    """
    import lz4.block as lzb
    out = bytearray(LZ4_LEGACY_MAGIC)
    for i in range(0, len(data), step):
        blk = lzb.compress(data[i:i + step], mode="high_compression",
                           compression=level, store_size=False)
        out += struct.pack("<I", len(blk)) + blk
    out += LZ4_END
    return bytes(out)


def lz4_legacy_blocks(raw):
    """数出 legacy 流的块数与最大块长（和原厂对比用）。"""
    pos, sizes = 4, []
    while pos + 4 <= len(raw):
        n = struct.unpack_from("<I", raw, pos)[0]
        if n == 0xFFFFFFFF:
            break
        sizes.append(n)
        pos += 4 + n
    return sizes


def read_vendor_ramdisk(path):
    b = open(path, "rb").read()
    if b[:8] != b"VNDRBOOT":
        raise SystemExit("不是 vendor_boot 镜像（magic=%r）" % b[:8])
    ver = struct.unpack_from("<I", b, 8)[0]
    page = struct.unpack_from("<I", b, 12)[0]
    vr_size = struct.unpack_from("<I", b, 24)[0]
    if page <= 0 or vr_size <= 0 or page + vr_size > len(b):
        raise SystemExit("vendor_boot 头异常：page=%d vr_size=%d file=%d"
                         % (page, vr_size, len(b)))
    raw = b[page:page + vr_size]
    data, kind = decompress(raw)
    return data, kind, dict(ver=ver, page=page, vr_size=vr_size,
                            blocks=lz4_legacy_blocks(raw))


def patch_prop_default(body):
    """prop.default 里两处等长替换；两处都必须恰好命中一次。"""
    for old, new in ((b"ro.adb.secure=1", b"ro.adb.secure=0"),
                     (b"ro.debuggable=0", b"ro.debuggable=1")):
        n = body.count(old)
        if n != 1:
            raise SystemExit("prop.default 里 %r 命中 %d 次（期望 1）" % (old, n))
        body = body.replace(old, new)
    return body


def build_ramdisk(ents, drop_modules):
    kept, dropped, dropped_bytes = [], 0, 0
    for name, mode, body in ents:
        if name == "TRAILER!!!":
            continue
        if drop_modules and name.startswith("lib/modules/"):
            dropped += 1
            dropped_bytes += len(body)
            continue
        kept.append((name, mode, body))
    kept.append(("TRAILER!!!", 0, b""))
    return kept, dropped, dropped_bytes


def selfcheck(blob, page, cap):
    cdata, ckind = decompress(blob[page:page + cap])
    cents = list(cpio_entries(cdata))
    cnames = {n: body for n, _m, body in cents}
    cprop = cnames["prop.default"].decode("latin1")
    print("== 自检 ==")
    print("  解压后 cpio=%d (%s)；条目 %d" % (len(cdata), ckind, len(cents) - 1))
    print("  system/bin/recovery=%s；system/bin/adbd=%s；lib/modules 条目=%d"
          % ("system/bin/recovery" in cnames,
             "system/bin/adbd" in cnames,
             sum(1 for n in cnames if n.startswith("lib/modules/"))))
    for line in cprop.splitlines():
        if line.startswith(("ro.adb.secure", "ro.debuggable", "persist.sys.usb.config")):
            print("  prop: %s" % line)
    ok = ("ro.adb.secure=0" in cprop) and ("ro.debuggable=1" in cprop)
    print("  结论: %s" % ("OK" if ok else "失败：prop 没改到"))
    return ok


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--vendor-boot", required=True)
    ap.add_argument("--base", required=True, help="提供 boot.img 头与（默认）kernel 的原厂 boot")
    ap.add_argument("--out", required=True)
    ap.add_argument("--kernel", help="换成这颗 kernel（默认沿用 base 里的）")
    ap.add_argument("--keep-modules", action="store_true")
    ap.add_argument("--inplace-vendor", action="store_true",
                    help="产出 vendor_boot.img：只在原 ramdisk 区域原地替换，头部/dtb 不动")
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args()

    data, kind, info = read_vendor_ramdisk(a.vendor_boot)
    print("== vendor_boot ==")
    print("  ver=%d page=%d vendor_ramdisk_size=%d  解压后 cpio=%d (%s)"
          % (info["ver"], info["page"], info["vr_size"], len(data), kind))
    print("  原压缩流 %d 块，最大块 %d B"
          % (len(info["blocks"]), max(info["blocks"]) if info["blocks"] else 0))

    ents = list(cpio_entries(data))
    names = [n for n, _m, _b in ents]
    print("  cpio 条目 %d 个" % (len(ents) - 1))
    for must in ("system/bin/recovery", "system/etc/init/hw/init.rc", "prop.default"):
        if must not in names:
            raise SystemExit("recovery 根里缺 %s —— 这不是有效的 recovery ramdisk" % must)

    idx = names.index("prop.default")
    old_body = ents[idx][2]
    new_body = patch_prop_default(old_body)
    ents[idx] = (ents[idx][0], ents[idx][1], new_body)
    print("  = prop.default %d -> %d B（ro.adb.secure=0 / ro.debuggable=1）"
          % (len(old_body), len(new_body)))

    ents, dropped, dropped_bytes = build_ramdisk(ents, not a.keep_modules)
    if dropped:
        print("  - 丢弃 lib/modules 下 %d 个条目（%.1f MB）" % (dropped, dropped_bytes / 1e6))
    print("  保留 %d 条目 / %.1f MB（未压缩）"
          % (len(ents) - 1, sum(len(b) for _n, _m, b in ents) / 1e6))

    cpio = cpio_build(ents)
    ram = compress_lz4_legacy(cpio)
    print("  cpio=%d -> lz4 legacy=%d B（%.1f MB，%d 块）"
          % (len(cpio), len(ram), len(ram) / 1e6, len(lz4_legacy_blocks(ram))))

    if a.verify_only:
        print("== verify-only：不写文件 ==")
        return 0

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)

    if a.inplace_vendor:
        if not a.keep_modules:
            raise SystemExit("--inplace-vendor 必须配 --keep-modules（rec 依赖 lib/modules）")
        b = bytearray(open(a.vendor_boot, "rb").read())
        page, cap = info["page"], info["vr_size"]
        if len(ram) > cap:
            raise SystemExit(
                "重压后 %d B > 原 vendor ramdisk 区域 %d B（超 %d），原地放不下。\n"
                "  不要改成重排：ramdisk 之后那段不是裸 FDT（前面有 60 B 包装头），重排会丢。\n"
                "  先核对压缩参数（8 MiB / level 12）。" % (len(ram), cap, len(ram) - cap))
        b[page:page + cap] = ram + bytes(cap - len(ram))
        open(a.out, "wb").write(bytes(b))
        print("== 写出 %s（%d B，与原 dump 同尺寸）==" % (a.out, len(b)))
        print("  ramdisk 区域 %d B，新流 %d B，尾部补零 %d B"
              % (cap, len(ram), cap - len(ram)))
        ok = selfcheck(bytes(b), page, cap)
        print("  头部/dtb：未改动（只覆盖了 offset %d..%d）" % (page, page + cap))
        return 0 if ok else 1

    base = open(a.base, "rb").read()
    binfo = parse(base)
    print("== base boot.img ==")
    print("  ver=%d kernel=%d ramdisk=%d cmdline=%r"
          % (binfo["ver"], binfo["kernel_size"], binfo["ramdisk_size"],
             binfo.get("cmdline", "")))
    if a.kernel:
        kernel = open(a.kernel, "rb").read()
        print("  kernel 换成 %s（%d B）" % (a.kernel, len(kernel)))
    else:
        koff = binfo["kernel_off"]
        kernel = base[koff:koff + binfo["kernel_size"]]
        print("  kernel 沿用 base（%d B）" % len(kernel))

    hdr = bytearray(base[:PAGE])
    struct.pack_into("<I", hdr, 8, len(kernel))
    struct.pack_into("<I", hdr, 12, len(ram))
    if binfo["ver"] >= 4:
        struct.pack_into("<I", hdr, 1580, 0)      # 不带 AVB 签名段（LK 侧自行合成）

    out = bytes(hdr)
    out += kernel + bytes(align(len(kernel)) - len(kernel))
    out += ram + bytes(align(len(ram)) - len(ram))
    open(a.out, "wb").write(out)
    print("== 写出 %s（%d B / %.1f MB）==" % (a.out, len(out), len(out) / 1e6))

    chk = open(a.out, "rb").read()
    cinfo = parse(chk)
    print("  header ver=%d kernel=%d ramdisk=%d 总大小=%d"
          % (cinfo["ver"], cinfo["kernel_size"], cinfo["ramdisk_size"], len(chk)))
    ok = selfcheck(chk, cinfo["ramdisk_off"], cinfo["ramdisk_size"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
