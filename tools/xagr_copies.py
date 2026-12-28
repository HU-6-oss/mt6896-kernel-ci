#!/usr/bin/env python3
"""按 XAGR 副本列出唯一标识（build-id），用于确认“这份日志是哪次构建”。

为什么需要它：ring 里会同时躺着 7 份以上历史副本，而内核打印的
`7.3.0-z8+ #N` 里的 #N 只是 localversion 自增，CI 复用缓存时会回退或
重复（已实测：#18 出现在两次不同内容的构建里）。所以 **不能用 #N 认人**。

唯一可靠的身份是 panic 行末尾那串 40 位十六进制：
    Kernel panic - ... 7.3.0-z8+ #18 PREEMPT  bfdceac06af9a33499fadc0bcbf45d5c40db0c6c
它是构建出的镜像自身的内容哈希，每次构建都不同。

用法：
    python tools/xagr_copies.py <dump>            # 列出所有副本的身份
    python tools/xagr_copies.py <dump> --grep-re <正则>   # 只列匹配的副本偏移
"""

import re
import struct
import sys

MAGIC = 0x52474158  # "XAGR" little-endian
RING_OFF = 0x2000
RING_SZ = 0xE000
DEFAULT_OFFSET = 0x7FFBF000  # 在整分区 dump 中的绝对偏移

BUILD_RE = re.compile(r"#(\d+)\s+PREEMPT\s+([0-9a-f]{40})")
# 用来判断“这份副本是不是本次构建”的内容特征
FEATURES = (
    "XAGA-MMINFRA: probe ret=0",
    "Subsys clk get fail -517 (skipped)",
    "early ioremap leak",
    "XAGA-SCPSYS-DBG",
    "XAGA-PLAT: ",
)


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


def ring_text(buf, off, cursor=None, total=None):
    """按环形语义取正文。

    之前这里是线性切片，只有在 total <= RING_SZ（没写满、没回绕）时才正确。
    一旦日志量超过 56 KB，内核会覆盖最旧的内容，逻辑起点是 cursor：
        total <= RING_SZ : 正文就是 body[0:total]
        total >  RING_SZ : 最旧的在 cursor 处，逻辑顺序为 body[cursor:] + body[:cursor]
    不处理回绕会把日志读成乱序，进而把"没看到某行"误判成"没发生某件事"。
    """
    body = buf[off + RING_OFF:off + RING_OFF + RING_SZ]
    if total is None or total <= RING_SZ:
        end = len(body) if total is None else min(total, len(body))
        return body[:end].decode("utf-8", "replace")
    c = cursor % RING_SZ
    return (body[c:] + body[:c]).decode("utf-8", "replace")


def describe(buf, off, cursor, total):
    txt = ring_text(buf, off, cursor, total)
    m = BUILD_RE.search(txt)
    bn = f"#{m.group(1)}" if m else "#?"
    bid = m.group(2)[:16] if m else "?"
    feats = "".join("1" if f in txt else "0" for f in FEATURES)
    return (f"@0x{off:<9X} total={total:<7d} build={bn:<5s} id={bid:<16s} "
            f"feat[{feats}] ufshcd={txt.count('ufshcd')}"), txt


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    buf = open(path, "rb").read()
    copies = find_copies(buf)
    if not copies:
        print("没找到 XAGR 头。")
        return 1

    print(f"文件 {len(buf)} B，共 {len(copies)} 份副本")
    print("特征位顺序: " + " | ".join(FEATURES))
    rows = []
    for off, cursor, total in copies:
        line, txt = describe(buf, off, cursor, total)
        rows.append((off, line, txt))
        print("  " + line)

    if "--grep-re" in sys.argv:
        pat = re.compile(sys.argv[sys.argv.index("--grep-re") + 1])
        hit = [off for off, _l, txt in rows if pat.search(txt)]
        print("\n匹配 --grep-re 的副本偏移: " + ", ".join(f"0x{o:X}" for o in hit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
