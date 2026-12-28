import os
import sys

D = r"C:\Users\Administrator\Desktop\linux-kernel\z8-dump\extracted"

from fdt import Fdt

for fn in ["vendor_boot-00.dtb", "dtbo-00.dtb"]:
    p = os.path.join(D, fn)
    print("=" * 70)
    print(fn, os.path.getsize(p), "bytes")
    try:
        f = Fdt(p)
    except Exception as e:
        print("  解析失败:", e)
        continue

    root = f.root
    print("root:", root.name)
    print("root 属性:", [pr.name for pr in root.props][:20])
    for name in ("model", "compatible"):
        for pr in root.props:
            if pr.name == name:
                print(f"  {name} =", pr.value)
    print("子节点:", [n.name for n in root.subnodes][:30])

    # 收集所有 compatible
    compats = {}

    def walk(node, path=""):
        here = path + "/" + node.name
        for pr in getattr(node, "props", []):
            if pr.name == "compatible":
                v = pr.value
                v = v.decode() if isinstance(v, bytes) else str(v)
                v = v.rstrip("\x00").replace("\x00", " | ")
                compats.setdefault(v, []).append(here)
        for sub in getattr(node, "subnodes", []):
            walk(sub, here)

    walk(root)
    print(f"\n不同 compatible 总数: {len(compats)}")
    keys = ["touch", "panel", "charg", "batt", "finger", "fp", "wifi", "wlan", "nfc", "mt6896", "mt636", "vivo", "qcom"]
    print("\n-- 关键词命中 --")
    for c, paths in compats.items():
        low = c.lower()
        if any(k in low for k in keys):
            print(f"  {c}   ({len(paths)} 处)")
    print("\n-- 全部 compatible（前 80）--")
    for c in sorted(compats)[:80]:
        print("  ", c)
