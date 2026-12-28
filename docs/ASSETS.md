# 资产清单 —— 什么在 git 里，什么不在，怎么重新造出来

> 2026-12-28 应急落盘。触发原因：本机出现异常崩溃风险，而 `git log` 停在 `41daa27`（12/18），
> 之后 27 轮迭代只存在于本地磁盘。
>
> 逐文件 `sha256` 全表：`data/manifest-sha256.txt`（187 行，含未入库的大文件）。

## 1. 已进 git（可直接 clone 回来）

| 类别 | 位置 | 说明 |
|---|---|---|
| 补丁 | `patches/0001..0010` | 面板、quiet ioremap、clk_ignore_unused、mminfra、mt6363、scpsys 供应商 dump、UFS LSDB quirk、遥测块、看门狗 |
| 构建入口 | `configs/`、`.github/workflows/` | `tree.txt` 钉树 sha；`z8-build/z8-fast/z8-probe/z8-sync-tree/ksu-lkm/vendor-modules` |
| 工具 | `tools/`（19 个） | 取证（`xagr_*`、`expdb_pull`）、下载（`par_fetch`）、重打包（`boot_ramdisk`、`rec_adb_img`、`repack_boot`）、规程（`preflight`、`cycle_device`、`wait_and_pull`） |
| 测试 | `tests/run_tests.py` | 15 个断言，ALL PASS |
| 文档 | `docs/FIXLOG.md`、`PROTOCOL.md`、`HANDOFF-*.md`、`AGENTS.md` | 台账 / 规程 / 交接 / 工作规范 |
| 小证据 | `data/expdb/`、`data/logs/`、`data/device-info/`、`data/tree-ref/`、`data/xaga-7.3-meta/`、`data/z8-dump/extracted/` | 共 132 个文件 / 29.5 MB：历史 `log_*.txt`、`pstore*`、`misc*.bin`、`vbmeta_*`、`policy_*`、`slot*`、`dmesg_head.txt`、`dt.tar`、`*.dts/*.dtb`、`boot_ramdisk`、tree 参考源码、`.work` 下的分析笔记 |

## 2. 没进 git（体积原因）

GitHub 单文件硬上限 100 MB，以下都是 96–216 MB，只能挂 Release asset。**sha256 见 `data/manifest-sha256.txt`**。

> **上传状态（2026-12-28）**：Release [`assets-20261228`](https://github.com/MengWanYu/mt6896-kernel-ci/releases/tag/assets-20261228) 已收
> `vendor_boot.img`、`boot.img`、`fnb3.bin`、`md1img.img`、`vendor_dlkm.img` 五个，共 490 MB。
> 校验方式：GitHub 服务端算出的 `digest` 与本地 sha256 **逐字节一致** ——
> `vendor_boot.img` `17f41d8b…1c7dd972`、`boot.img` `f95cff00…77d2bd22`、`fnb3.bin` `93102d5a…f013572e`、`md1img.img` `5a101296…2554d5e7`、`vendor_dlkm.img` `798f3fdc…ea9ea5ef`。
> 核对命令：`gh api repos/MengWanYu/mt6896-kernel-ci/releases/tags/assets-20261228 --jq '.assets[] | "\(.name) \(.digest)"'`

| 文件 | 大小 | sha256(前16) | 可重生成？ |
|---|---|---|---|
| `z8-dump/vendor_boot.img` | 128.0 MB | `17f41d8b…` | ❌ 只能从设备重 dump（**含整个 recovery 根**，最关键） |
| `z8-dump/boot.img` | 96.0 MB | `f95cff00…` | ❌ 只能从设备重 dump（原厂 boot 分区） |
| `expdb/fnb3.bin` = `full_fnb3.bin` | 128.0 MB | `93102d5a…` | ❌ expdb 被反复擦写，历史副本不可再现 |
| `z8-dump/md1img.img` | 67.6 MB | `5a101296…` | ⚠️ 可从设备重 dump / vivo OTA 取 |
| `z8-dump/vendor_dlkm.img` | 44.3 MB | `798f3fdc…` | ⚠️ 同上 |
| `z8-dump/vendor_ramdisk.{cpio,lz4}` | 215.5 / 84.6 MB | 见清单 | ✅ 从 `vendor_boot.img` 解出 |
| `z8-dump/vendor_boot_{novr,recompress,novr_padded}.img` | 85–128 MB | 见清单 | ✅ 由 `vendor_boot.img` 派生 |
| `z8-dump/boot_z8_pad{96,112}.img` | 96 / 112 MB | 见清单 | ✅ 由 CI 产物 + `repack_boot` 派生 |
| `z8-dump/boot_{avb,stock_trim}.img` | 21 MB ×2 | 见清单 | ✅ 由 `boot.img` 裁剪/加 AVB 派生 |
| `z8-dump/extracted/vmlinux.bin` | 49.4 MB | 见清单 | ✅ 由 `extracted/kernel.bin` 解压 |
| `expdb/` 里其余 17 个 128 MB 副本 | 128 MB ×17 | 见清单 | ❌ 但已被 `data/expdb/*.txt` 的文本摘录覆盖 |

## 3. 派生镜像（本地 `.work/`，随时能重造）

```bash
# rec 带 adb —— vendor_boot 版（原地替换 ramdisk 区，头部/dtb 不动）
python tools/rec_adb_img.py --vendor-boot z8-dump/vendor_boot.img \
    --base z8-dump/boot_stock_trim.img \
    --out .work/vendor_boot_rec_adb.img --keep-modules --inplace-vendor
# → 134,217,728 B  sha256 ada2fcc286182ece…

# rec 带 adb —— boot.img 版（RAM 起，不写分区；丢了 lib/modules）
python tools/rec_adb_img.py --vendor-boot z8-dump/vendor_boot.img \
    --base z8-dump/boot_stock_trim.img --out .work/boot_rec_adb.img
# → 80,101,376 B   sha256 674e195f9e28d53b…
```

改动只有 `prop.default` 两行：`ro.adb.secure=1→0`、`ro.debuggable=0→1`。
走官方 `init.rc` 里既有的路径：`on fs && ro.debuggable=1 → setprop sys.usb.config adb → start adbd`。

## 4. 换机后的恢复顺序

1. `git clone https://github.com/MengWanYu/mt6896-kernel-ci`（代码 + 补丁 + 文档 + 小证据全在这）。
2. 从 Release `assets-20261228` 取 `vendor_boot.img`、`boot.img`、`fnb3.bin`，按 `data/manifest-sha256.txt` 校验。
3. `python tests/run_tests.py` 应 15 断言全绿。
4. 设备侧：`python tools/expdb_pull.py` 需要 `Z8_SN=10AE4Y0MDE000BL`；上机前 `python tools/preflight.sh`。
5. 需要 rec 带 adb 时，用 §3 的两条命令重造，别从别处拷。
