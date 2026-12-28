#!/usr/bin/env python3
"""解 XAGR 环外的遥测块（patch 0009 引入）。

为什么要它：文本环只有 56 KB，一次启动写 150 KB+，必然回绕；而"日志里没有某行"
既可能是没发生、也可能是被覆盖——这在本项目里已经导致三次错误结论。
遥测块在环外（0x0040 起，文本环在 0x2000），回绕不会碰它，于是：

    位为 1  = 确实发生过
    位为 0  = 确实没发生（而不是"没看到"）

用法：
    python tools/xagr_telemetry.py <dump>            # 所有带遥测的副本
    python tools/xagr_telemetry.py <dump> --strict   # 没有遥测块时返回 1
"""
import struct
import sys

MAGIC = 0x52474158          # "XAGR"
TM_MAGIC = 0x54474158       # "XAGT"
RING_OFF = 0x2000
RING_SZ = 0xE000

OFF_TM_MAGIC = 0x0040
OFF_TM_VER = 0x0044
OFF_TM_SEQ = 0x0048
OFF_TM_UTS = 0x0050
LEN_TM_UTS = 64
OFF_MILE_LO = 0x00A0
OFF_MILE_HI = 0x00A4
OFF_EV_HEAD = 0x00B8
OFF_EV = 0x00C0
EV_CNT = 16
EV_SZ = 16

MILESTONES = {
    0: "KERNEL_LATE",
    1: "SCPSYS",
    2: "UFS_PROBE",
    3: "UFS_SCSI",
    4: "DM",
    5: "EROFS",
    6: "VOLD",
    7: "DATA",
    8: "ADBD",
}


def find_copies(buf):
    out = []
    i = buf.find(b"XAGR")
    while i >= 0:
        if i % 4 == 0 and i + 12 <= len(buf):
            magic, cursor, total = struct.unpack_from("<III", buf, i)
            if magic == MAGIC and 0 <= cursor <= RING_SZ * 4 and total < (1 << 26):
                out.append((i, cursor, total))
        i = buf.find(b"XAGR", i + 1)
    return out


def decode(buf, off):
    tm_magic = struct.unpack_from("<I", buf, off + OFF_TM_MAGIC)[0]
    if tm_magic != TM_MAGIC:
        return None
    ver, seq = struct.unpack_from("<II", buf, off + OFF_TM_VER)
    uts = buf[off + OFF_TM_UTS: off + OFF_TM_UTS + LEN_TM_UTS].split(b"\x00")[0].decode("latin1")
    lo, hi = struct.unpack_from("<II", buf, off + OFF_MILE_LO)
    bits = lo | (hi << 32)
    head = struct.unpack_from("<I", buf, off + OFF_EV_HEAD)[0]
    events = []
    n = min(head, EV_CNT)
    for k in range(n):
        idx = (head - n + k) % EV_CNT
        base = off + OFF_EV + idx * EV_SZ
        code, arg, s, _pad = struct.unpack_from("<IIII", buf, base)
        events.append((code, arg, s))
    return {"ver": ver, "seq": seq, "uts": uts, "bits": bits, "head": head, "events": events}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    buf = open(sys.argv[1], "rb").read()
    copies = find_copies(buf)
    if not copies:
        print("没找到 XAGR 头。")
        return 2

    found = 0
    for off, cursor, total in copies:
        tm = decode(buf, off)
        if not tm:
            continue
        found += 1
        print("===== @0x%X  total=%d  boot_seq=%d  ver=%d  uts=%s ====="
              % (off, total, tm["seq"], tm["ver"], tm["uts"]))
        print("  里程碑位图 = 0x%016x" % tm["bits"])
        for bit in sorted(MILESTONES):
            mark = "YES" if (tm["bits"] >> bit) & 1 else "no "
            print("    [%s] %2d %s" % (mark, bit, MILESTONES[bit]))
        print("  事件环 head=%d，最近 %d 条：" % (tm["head"], len(tm["events"])))
        for code, arg, seq in tm["events"]:
            print("    code=0x%08x arg=0x%08x seq=%d" % (code, arg, seq))

    if not found:
        print("副本里没有 XAGT 遥测块（内核可能还没打 0009，或启动未到 arm 之后）。")
        return 1 if "--strict" in sys.argv else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
