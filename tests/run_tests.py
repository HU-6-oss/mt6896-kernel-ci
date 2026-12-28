#!/usr/bin/env python3
"""判据工具的回归测试（不需要设备、不需要真实 dump）。

为什么要有：`xagr_copies.py` / `xagr_verdict.py` 曾在"环形缓冲回绕"上给出误导结果
（把"日志被覆盖"报成"功能回退"），而当时没有任何测试能发现。

规矩（见同目录 README）：
  - 期望值**手写**，不由被测工具生成；
  - 用例自己构造最小的合成 ring，不依赖 128 MB 的真实 dump。

用法：python tests/run_tests.py     （返回码 0 = 全过）
"""
import io
import os
import struct
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
sys.path.insert(0, TOOLS)

import xagr_copies  # noqa: E402
import xagr_verdict  # noqa: E402

MAGIC = 0x52474158  # "XAGR"
HEAD_OFF = 0x1000
RING_SZ = xagr_copies.RING_SZ

failures = []


def check(name, got, want):
    if got == want:
        print("  PASS " + name)
    else:
        print("  FAIL " + name)
        print("        got  = %r" % (got,))
        print("        want = %r" % (want,))
        failures.append(name)


def build_dump(text=None, total=0, cursor=0, body_fill=None):
    """构造最小 dump：HEAD_OFF 处放 XAGR 头，正文环在 HEAD_OFF+RING_OFF。"""
    size = HEAD_OFF + xagr_copies.RING_OFF + RING_SZ + 0x1000
    buf = bytearray(size)
    struct.pack_into("<III", buf, HEAD_OFF, MAGIC, cursor, total)
    base = HEAD_OFF + xagr_copies.RING_OFF
    if body_fill is not None:
        for i in range(RING_SZ):
            buf[base + i] = body_fill(i)
    if text:
        buf[base:base + len(text)] = text
    return bytes(buf)


def write_tmp(buf):
    fd, path = tempfile.mkstemp(suffix=".bin")
    with os.fdopen(fd, "wb") as f:
        f.write(buf)
    return path


def run_verdict(path):
    argv_bak = sys.argv[:]
    sys.argv = ["xagr_verdict.py", path]
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            xagr_verdict.main()
    finally:
        sys.argv = argv_bak
    return out.getvalue()


def main():
    print("== 1) ring_text：未回绕时正文就是 body[:total] ==")
    buf = build_dump(b"HELLO" + bytes([10]), total=6, cursor=6)
    check("no-wrap text", xagr_copies.ring_text(buf, HEAD_OFF, 6, 6), "HELLO" + chr(10))

    print("== 2) ring_text：回绕后逻辑起点是 body[cursor] ==")
    buf = build_dump(total=RING_SZ + 10, cursor=10, body_fill=lambda i: 65 + i % 26)
    txt = xagr_copies.ring_text(buf, HEAD_OFF, 10, RING_SZ + 10)
    check("wrap first char", txt[0], chr(65 + 10))
    check("wrap length", len(txt), RING_SZ)

    print("== 3) find_copies：能从合成 dump 里找到唯一副本并读出 total ==")
    path = write_tmp(build_dump(b"X", total=2, cursor=2))
    try:
        cs = xagr_copies.find_copies(open(path, "rb").read())
        check("copies count", len(cs), 1)
        check("copies total", cs[0][2], 2)
    finally:
        os.unlink(path)

    print("== 4) verdict：三级全过（未回绕）==")
    ok_text = (
        "mtk-scpsys-mt6895 1c001000.power-controller: XAGA-SCPSYS: registered 40 power domains\n"
        "ufshcd-mtk 112b0000.ufshci: probe start\n"
        "scsi host0: ufshcd\n"
        "init: /dev/block/by-name/system mounted\n"
    ).encode()
    path = write_tmp(build_dump(ok_text, total=len(ok_text), cursor=len(ok_text)))
    try:
        text = run_verdict(path)
        l12 = [ln for ln in text.splitlines() if ln.strip().startswith(("\u2460", "\u2461"))]
        l3 = [ln for ln in text.splitlines() if ln.strip().startswith("\u2462")]
        check("①② 均为 PASS", all("PASS" in ln for ln in l12) and len(l12) == 2, True)
        check("③ 为 PASS", bool(l3) and "PASS" in l3[0], True)
    finally:
        os.unlink(path)

    print("== 5) verdict：回绕时必须判 SKIP，而不是 FAIL ==")
    late = "init: /dev/block/by-name/system mounted\n".encode()
    buf = build_dump(late, total=RING_SZ * 2, cursor=len(late))
    path = write_tmp(buf)
    try:
        text = run_verdict(path)
        check("出现 SKIP", "SKIP" in text, True)
        l12 = [ln for ln in text.splitlines() if ln.strip().startswith(("\u2460", "\u2461"))]
        check("①② 不含 FAIL", any("FAIL" in ln for ln in l12), False)
    finally:
        os.unlink(path)

    print()
    if failures:
        print("!! %d 个用例未通过: %s" % (len(failures), ", ".join(failures)))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
