#!/usr/bin/env python3
"""按三级判据分析一份 expdb dump，并明确"这份是不是本次构建"。

用法：
    python tools/xagr_verdict.py <dump> --expect-commit <sha8>

为什么需要它：
  1. expdb 长期保留 7 份以上历史副本，#N 会回退/重复，只有 build-id 唯一；
  2. 三级判据要连着看：scpsys 是否注册 → ufshcd 是否出现 → /dev/block 与 init
     分区是否出现；只看其中一条会被"probe 根本没被调用"骗过去。

退出码：0 = 三级全过；1 = 有判据未过（正常，说明还没打通）；2 = 用法/文件错误。
"""

import re
import struct
import sys

MAGIC = 0x52474158
RING_OFF = 0x2000
RING_SZ = 0xE000
BUILD_RE = re.compile(r"#(\d+)\s+PREEMPT\s+([0-9a-f]{40})")

# ---- 三级判据 -------------------------------------------------------------
L1 = [                       # ① 电源域注册
    (r"mtk-scpsys-mt6895 .*registered \d+ power domains", "scpsys registered"),
    (r"XAGA-LINK scpsys: dev=.* drv=\S+", "XAGA-LINK scpsys 有驱动"),
    (r"XAGA-LINK scpsys:   <- supplier .* drv=(?!NONE)\S+", "scpsys 某个供应商已绑"),
]
L1_BAD = [
    (r"XAGA-LINK scpsys:   <- supplier .* drv=NONE", "scpsys 仍有供应商没驱动"),
    (r"drv=NONE", "XAGA-SCPSYS-DBG 显示 drv=NONE"),
]
L2 = [                       # ② UFS 主机控制器真的在跑
    (r"ufshcd", "出现 ufshcd"),
    (r"ufshci", "出现 ufshci"),
    (r"XAGA-LINK ufshci: dev=.* drv=\S+", "XAGA-LINK ufshci 有驱动"),
    (r"scsi host\d+", "注册了 scsi host"),
    # 原厂 DT 没有 phys 属性，驱动会打这条 dev_notice 后继续；
    # 它出现即证明 ufs-mediatek 的 probe 真的被调用了（而不是被 fw_devlink 挡在门外）
    (r"phys node not found", "ufs-mediatek probe 已进入"),
    (r"ufs_mtk", "ufs-mediatek 相关打印"),
]
L3 = [                       # ③ 分区挂上了
    (r"/dev/block", "出现 /dev/block"),
    (r"init: .*partition", "init 报分区相关"),
]
L3_BAD = [
    (r"Failed to mount required partitions early", "init 仍然挂不上分区"),
    (r"partition\(s\) not found", "init 轮询超时找不到分区"),
]


def copies(buf):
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
    """按环形语义取正文；不处理回绕会把日志读成乱序。

        total <= RING_SZ : 正文就是 body[0:total]
        total >  RING_SZ : 最旧的在 cursor 处，逻辑顺序为 body[cursor:] + body[:cursor]
    """
    body = buf[off + RING_OFF:off + RING_OFF + RING_SZ]
    if total is None or total <= RING_SZ:
        end = len(body) if total is None else min(total, len(body))
        return body[:end].decode("utf-8", "replace")
    c = cursor % RING_SZ
    return (body[c:] + body[:c]).decode("utf-8", "replace")


def hit(pat, txt):
    m = re.search(pat, txt)
    return m.group(0)[:110] if m else None


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    buf = open(sys.argv[1], "rb").read()
    exp = None
    if "--expect-commit" in sys.argv:
        exp = sys.argv[sys.argv.index("--expect-commit") + 1].lower()[:8]

    cs = copies(buf)
    if not cs:
        print("没找到 XAGR 头。")
        return 2

    print(f"文件 {len(buf)} B，共 {len(cs)} 份副本")
    rows = []
    for off, cur, tot in cs:
        txt = ring_text(buf, off, cur, tot)
        m = BUILD_RE.search(txt)
        bid = m.group(2)[:16] if m else "?"
        bn = "#" + m.group(1) if m else "#?"
        rows.append((off, tot, bn, bid, txt))
        print(f"  @0x{off:<9X} total={tot:<7d} {bn:<5s} id={bid}")

    # 选"最新写入"的那份：PL_LOG_STORE 按环形顺序落盘，offset 最大的通常是最近一次；
    # 但绝不据此下结论——下面把每份都过一遍判据，并标出是否是本次构建。
    print("\n===== 逐份过判据 =====")
    overall = 1
    for off, tot, bn, bid, txt in rows:
        l1 = [h for p, _ in L1 if (h := hit(p, txt))]
        l1b = [h for p, _ in L1_BAD if (h := hit(p, txt))]
        l2 = [h for p, _ in L2 if (h := hit(p, txt))]
        l3 = [h for p, _ in L3 if (h := hit(p, txt))]
        l3b = [h for p, _ in L3_BAD if (h := hit(p, txt))]
        print(f"\n--- @0x{off:X} {bn} id={bid} ---")
        # 环被写满并绕圈后，只剩最后 RING_SZ 字节，scpsys/UFS 的早期打印必然丢失。
        # 这时 ①② 报 FAIL 是误导，应当明确标 SKIP。
        wrapped = tot > RING_SZ
        v1 = "SKIP" if wrapped else ("PASS" if (l1 and not l1b) else "FAIL")
        v2 = "SKIP" if wrapped else ("PASS" if l2 else "FAIL")
        print(f"  ① 电源域 : {v1}   命中={l1}  反证={l1b}")
        print(f"  ② UFS   : {v2}   命中={l2}"
              + ("   （环已回绕 total=%d > %d，早期日志不可用）" % (tot, RING_SZ) if wrapped else ""))
        print(f"  ③ 分区   : {'PASS' if (l3 and not l3b) else 'FAIL'}"
              f"   命中={l3}  反证={l3b}")
        if l1 and not l1b and l2 and l3 and not l3b:
            overall = 0
            print("  ==> 三级全过，这一份是有效突破")
            break

    if exp:
        mine = [r for r in rows if r[3].startswith(exp)]
        print(f"\n--expect-commit {exp}: "
              + (f"找到 {len(mine)} 份匹配副本" if mine else "⚠ 没有任何副本的 build-id 以它开头"))
        if not mine:
            print("  注意：build-id 是镜像内容哈希，不是 commit 前 8 位。"
                  "这里只在你能确定 id 前 8 位等于 commit 时才有意义；"
                  "否则请改用「本次 total 与历史都不同」来认副本。")
    return overall


if __name__ == "__main__":
    raise SystemExit(main())
