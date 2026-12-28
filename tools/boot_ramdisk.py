#!/usr/bin/env python3
"""拆 / 重打 Android boot.img 的 ramdisk（v3/v4 头）。

用途：early adbd 需要在 ramdisk 里加一个 init.rc、改 prop.default，这类改动**本地就能做**，
不必等 CI 构建 20 分钟。

用法：
    python tools/boot_ramdisk.py <boot.img> ls
    python tools/boot_ramdisk.py <boot.img> cat <cpio 内路径>
    python tools/boot_ramdisk.py <boot.img> unpack <输出目录>
    python tools/boot_ramdisk.py <boot.img> repack <out.img> \
        [--kernel <Image.gz>] \
        [--set <cpio 内路径> <本地文件>]... \
        [--append <cpio 内路径> <本地文件>]...

repack 说明：
  - 保留原 header（cmdline/os_version 等）与 cpio 里的 mode/顺序；
  - 新 ramdisk 以**未压缩 cpio**写出（内核与 bootloader 都接受，避开 lz4 编码）；
  - `--set` 既可用于替换已有文件，也可用于新增（新条目 mode 取 0755）；
  - `--append` 把本地文件内容追加到已有 cpio 文件末尾。
"""
import gzip
import os
import struct
import sys

PAGE = 4096
NEWC = "070701"


def align(n, a=PAGE):
    return (n + a - 1) // a * a


def parse(b):
    if b[:8] != b"ANDROID!":
        raise SystemExit("不是 Android boot 镜像（magic 不符）")
    ver = struct.unpack_from("<I", b, 40)[0]
    if ver < 3:
        raise SystemExit("只支持 v3/v4 头（当前 ver=%d）" % ver)
    info = {
        "ver": ver,
        "kernel_size": struct.unpack_from("<I", b, 8)[0],
        "ramdisk_size": struct.unpack_from("<I", b, 12)[0],
        "os_version": struct.unpack_from("<I", b, 16)[0],
        "header_size": struct.unpack_from("<I", b, 20)[0],
        "cmdline": b[44:44 + 1536].split(b"\x00")[0].decode("latin1"),
        "signature_size": struct.unpack_from("<I", b, 1580)[0] if ver >= 4 else 0,
    }
    info["kernel_off"] = PAGE
    info["ramdisk_off"] = PAGE + align(info["kernel_size"])
    return info


def ramdisk_bytes(b, info):
    return b[info["ramdisk_off"]:info["ramdisk_off"] + info["ramdisk_size"]]


def decompress(raw):
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw), "gzip"
    # lz4 legacy（0x184C2102，小端 02 21 4C 18）
    if raw[:4] == b"\x02\x21\x4c\x18":
        try:
            import lz4.block as lzb
        except ImportError:
            raise SystemExit("ramdisk 是 lz4 压缩，需要 python-lz4（pip install lz4）")
        # 先按内核语义逐块解：[u32 块长][块] … 以 0xFFFFFFFF 结束
        pos, out, ok = 4, bytearray(), True
        while pos + 4 <= len(raw):
            n = struct.unpack_from("<I", raw, pos)[0]
            if n == 0xFFFFFFFF:
                return bytes(out), "lz4(legacy,blocked)"
            blk = raw[pos + 4:pos + 4 + n]
            if len(blk) != n:
                ok = False
                break
            try:
                blk_out = lzb.decompress(blk, uncompressed_size=8 << 20)
            except Exception:
                ok = False
                break
            out += blk_out
            pos += 4 + n
        if not ok or not out:
            # 回退：原厂镜像里那个 u32 与实际块长不完全一致，整段解（python-lz4 输出装满即停）
            for sz in (1 << 22, 1 << 23, 1 << 24, 1 << 25):
                try:
                    return lzb.decompress(raw[8:], uncompressed_size=sz), "lz4(legacy,raw)"
                except Exception:
                    continue
            raise SystemExit("lz4 legacy 解压失败")
        return bytes(out), "lz4(legacy)"
    if raw[:4] == b"\x04\x22\x4d\x18":
        try:
            import lz4.frame as lzf
        except ImportError:
            raise SystemExit("ramdisk 是 lz4 frame 压缩，需要 python-lz4")
        return lzf.decompress(raw), "lz4(frame)"
    if raw[:6] == b"070701" or raw[:6] == b"070702":
        return raw, "cpio(未压缩)"
    raise SystemExit("未知的 ramdisk 压缩格式，头 4 字节 = %s" % raw[:4].hex())


def cpio_entries(data):
    """遍历 newc cpio，产出 (name, mode, body)。"""
    i = 0
    while True:
        if data[i:i + 6] not in (b"070701", b"070702"):
            return
        f = [int(data[i + 6 + 8 * k: i + 6 + 8 * (k + 1)], 16) for k in range(13)]
        mode, filesize, namesize = f[1], f[6], f[11]
        name = data[i + 110:i + 110 + namesize - 1].decode("latin1")
        hdr = align(i + 110 + namesize, 4)
        body = data[hdr:hdr + filesize]
        yield name, mode, body
        i = align(hdr + filesize, 4)
        if name == "TRAILER!!!":
            return


def cpio_build(ents):
    out = bytearray()
    ino = 1
    for name, mode, body in ents:
        nb = name.encode("latin1") + b"\x00"
        fields = [ino, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(nb), 0]
        out += NEWC.encode() + "".join("%08x" % v for v in fields).encode()
        out += nb
        out += b"\x00" * (align(len(out), 4) - len(out))
        out += body
        out += b"\x00" * (align(len(out), 4) - len(out))
        ino += 1
    return bytes(out)


def compress_legacy(data):
    """按内核 unlz4 认识的 lz4 legacy 格式打包：magic + 每块[u32 长度][块] + 0xFFFFFFFF。

    原厂 ramdisk 就是这个格式（02 21 4C 18）。实测把 ramdisk 换成未压缩 cpio 会让设备挂死，
    所以重打包时必须保持同一编码；这里不复用原文件里那个语义不明的 u32。
    """
    try:
        import lz4.block as lzb
    except ImportError:
        raise SystemExit("需要 python-lz4（pip install lz4）")
    out = bytearray(b"!L")
    step = 8 << 20                      # 8 MiB 一块，与 lz4 -l 一致
    for i in range(0, len(data), step):
        chunk = data[i:i + step]
        # store_size=False：内核的 legacy 块前不带 python-lz4 的 4 字节长度前缀（块长由外层 u32 给）
        blk = lzb.compress(chunk, mode="high_compression", compression=9, store_size=False)
        out += struct.pack("<I", len(blk))
        out += blk
    out += struct.pack("<I", 0xFFFFFFFF)
    return bytes(out)


def cmd_ls(ents):
    print("== cpio 条目 %d 个 ==" % len(ents))
    for name, mode, body in ents:
        if name == "TRAILER!!!":
            continue
        print("  %7d  %04o  %s" % (len(body), mode & 0o7777, name))


def cmd_repack(argv):
    """argv: [boot.img, repack, out, ...flags]"""
    path, out_path = argv[0], argv[2]
    kernel_path = None
    compress = None
    sets, appends = [], []
    i = 3
    while i < len(argv):
        a = argv[i]
        if a == "--compress":
            compress = argv[i + 1]
            i += 2
        elif a == "--kernel":
            kernel_path = argv[i + 1]
            i += 2
        elif a == "--set":
            sets.append((argv[i + 1], argv[i + 2]))
            i += 3
        elif a == "--append":
            appends.append((argv[i + 1], argv[i + 2]))
            i += 3
        else:
            raise SystemExit("未知参数 %s" % a)

    b = open(path, "rb").read()
    info = parse(b)
    ents = [e for e in cpio_entries(decompress(ramdisk_bytes(b, info))[0])]
    names = [n for n, _m, _b in ents]

    for target, host in sets:
        body = open(host, "rb").read()
        key = target.lstrip("./")
        idx = next((k for k, n in enumerate(names) if n.lstrip("./") == key), None)
        if idx is None:
            ents.insert(len(ents) - 1, (target, 0o100755, body))
            names.insert(len(names) - 1, target)
            print("  + 新增 %s (%d B)" % (target, len(body)))
        else:
            ents[idx] = (ents[idx][0], ents[idx][1], body)
            print("  = 替换 %s (%d B)" % (target, len(body)))

    for target, host in appends:
        body = open(host, "rb").read()
        key = target.lstrip("./")
        idx = next((k for k, n in enumerate(names) if n.lstrip("./") == key), None)
        if idx is None:
            raise SystemExit("--append 目标不存在: %s" % target)
        ents[idx] = (ents[idx][0], ents[idx][1], ents[idx][2] + body)
        print("  ~ 追加 %s (+%d B)" % (target, len(body)))

    new_ram = cpio_build(ents)
    if compress == "lz4-legacy":
        raw_ram = compress_legacy(new_ram)
    elif compress in (None, "none"):
        raw_ram = new_ram
    else:
        raise SystemExit("未知 --compress %s（支持 none / lz4-legacy）" % compress)
    kernel = open(kernel_path, "rb").read() if kernel_path else \
        b[info["kernel_off"]:info["kernel_off"] + info["kernel_size"]]

    hdr = bytearray(b[:PAGE])
    struct.pack_into("<I", hdr, 8, len(kernel))
    struct.pack_into("<I", hdr, 12, len(raw_ram))
    if info["ver"] >= 4:
        struct.pack_into("<I", hdr, 1580, 0)  # 新镜像不带 AVB 签名段

    out = bytes(hdr)
    out += kernel + b"\x00" * (align(len(kernel)) - len(kernel))
    out += raw_ram + bytes(align(len(raw_ram)) - len(raw_ram))
    open(out_path, "wb").write(out)
    print("== 写出 %s ==" % out_path)
    print("  kernel=%d ramdisk=%d(%s) 总大小=%d"
          % (len(kernel), len(raw_ram), compress or "未压缩 cpio", len(out)))
    return 0


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    path, cmd = sys.argv[1], sys.argv[2]
    b = open(path, "rb").read()
    info = parse(b)
    if cmd == "repack":
        return cmd_repack(sys.argv[1:])

    data, kind = decompress(ramdisk_bytes(b, info))
    print("== boot 头 ==")
    print("  ver=%d kernel=%d ramdisk=%d(%s) sig=%d"
          % (info["ver"], info["kernel_size"], info["ramdisk_size"], kind, info["signature_size"]))
    print("  cmdline=%r" % info.get("cmdline", ""))
    ents = list(cpio_entries(data))

    if cmd == "ls":
        cmd_ls(ents)
        return 0
    if cmd == "cat":
        want = sys.argv[3]
        for name, mode, body in ents:
            if name.lstrip("./") == want.lstrip("./"):
                sys.stdout.write(body.decode("latin1"))
                return 0
        print("没找到 %s" % want)
        return 1
    if cmd == "unpack":
        out = sys.argv[3]
        n = 0
        for name, mode, body in ents:
            if name == "TRAILER!!!":
                continue
            dst = os.path.join(out, name.lstrip("./"))
            os.makedirs(os.path.dirname(dst) or out, exist_ok=True)
            with open(dst, "wb") as f:
                f.write(body)
            n += 1
        print("解出 %d 个文件到 %s" % (n, out))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
