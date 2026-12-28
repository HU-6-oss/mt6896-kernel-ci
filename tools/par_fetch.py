"""并行分块下载 GitHub Release 资产（绕开"单连接被限速"）。

为什么需要它（本机实测，2026-12-27）：
  单条连接从 api.github.com 拉资产        ~20–34 KB/s
  gh-proxy 单连接                        ~15–150 KB/s
  8 路并行                               ~169 KB/s
  16 路并行                              ~165 KB/s
  **32 路并行                             ~533 KB/s**（≈16 倍）

也就是说限速是按连接算的，多连接可以叠加。本工具把资产切成固定大小的块，
用线程池并发取 Range，块级失败重试，最后按序拼接并用 SHA256SUMS.txt 校验。

用法:
    python tools/par_fetch.py <tag> <文件名> <输出目录> [--workers 32] [--chunk 131072]
    python tools/par_fetch.py z8-boot boot_z8.img build-out5

校验：若输出目录里有同次发布的 SHA256SUMS.txt，自动比对；不一致则删文件并报错。
"""
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import urllib.request

API = "https://api.github.com/repos/MengWanYu/mt6896-kernel-ci"


def token() -> str:
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    except Exception:
        return os.environ.get("GH_TOKEN", "")


def asset_info(tag: str, name: str):
    req = urllib.request.Request(f"{API}/releases/tags/{tag}",
                                 headers={"Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    for a in d["assets"]:
        if a["name"] == name:
            return a["id"], a["size"], a["url"]
    raise SystemExit(f"release {tag} 里没有 {name}")


def fetch_chunk(url: str, off: int, size: int, tries: int = 10) -> bytes:
    last = None
    import time as _t
    for _try in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {token()}",
                "Accept": "application/octet-stream",
                "Range": f"bytes={off}-{off + size - 1}",
            })
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) == size:
                return data
            last = f"短读 {len(data)}/{size}"
        except Exception as e:  # noqa: BLE001
            last = repr(e)
            _t.sleep(min(1.0 * (_try + 1), 5.0))
    raise RuntimeError(f"块 @{off} 失败：{last}")


def expected_sha(outdir: str, name: str):
    p = os.path.join(outdir, "SHA256SUMS.txt")
    if not os.path.exists(p):
        return None
    for line in open(p, encoding="utf-8", errors="replace"):
        m = re.match(r"\s*([0-9a-f]{64})\s+\*?(.+?)\s*$", line)
        if m and m.group(2) == name:
            return m.group(1)
    return None


def main() -> int:
    tag, name, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    workers = 32
    chunk = 131072
    if "--workers" in sys.argv:
        workers = int(sys.argv[sys.argv.index("--workers") + 1])
    if "--chunk" in sys.argv:
        chunk = int(sys.argv[sys.argv.index("--chunk") + 1])

    aid, size, url = asset_info(tag, name)
    os.makedirs(outdir, exist_ok=True)
    dst = os.path.join(outdir, name)
    print(f"{name}: {size} B, {size // chunk + 1} 块, {workers} 路并行 -> {dst}")

    parts = [(o, min(chunk, size - o)) for o in range(0, size, chunk)]
    buf = bytearray(size)
    done = 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fetch_chunk, url, o, s): o for o, s in parts}
        for f in cf.as_completed(futs):
            o = futs[f]
            data = f.result()
            buf[o:o + len(data)] = data
            done += len(data)
            print(f"\r  进度 {done * 100 // size}%  ({done}/{size})", end="", flush=True)
    print()

    with open(dst, "wb") as fh:
        fh.write(buf)

    want = expected_sha(outdir, name)
    if want:
        import hashlib
        got = hashlib.sha256(bytes(buf)).hexdigest()
        if got != want:
            os.remove(dst)
            print(f"❌ sha256 不符：got {got} want {want}（已删除）")
            return 1
        print(f"✅ sha256 校验通过 {want}")
    else:
        print("（没找到 SHA256SUMS.txt，跳过校验）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
