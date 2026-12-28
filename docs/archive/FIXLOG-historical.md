# FIXLOG 历史快照（2026-12-27 阶段）

> 从 `docs/FIXLOG.md` 的 §3/§4/§6 搬来，**内容未删改**。
> 保留原因：台账规范要求"被推翻的结论不删"，这些是当时推理路径的原始记录。

## 3. 【历史快照 2026-12-27】当时的病灶判断

> **已过期**：当时认为"ufshci 因 regulator 永远 defer"，该结论已在 §12 被取代——UFS 现已被打通。保留原文仅为追溯当时的推理路径。

XAGR 日志（`expdb/full_after_xagr.bin`）原文摘录：

```text
platform 112b0000.ufshci: deferred probe pending:
        platform: wait for supplier /spmi@1c804000/pmic@4/regulators/VUFS12
init: Wait for partitions returned after 10002ms
init: BlockDevInitializer::InitDevices(std::set<std::string>):
        partition(s) not found after polling timeout:
        boot_a, metadata, super, vbmeta_a, vbmeta_system_a, vbmeta_vendor_a, vendor_boot_a
init: Failed to mount required partitions early ...
Kernel panic - not syncing: Attempted to kill init! exitcode=0x00007f00
CPU: 5 UID: 0 PID: 1 Comm: init Tainted: G W 7.3.0-z8+ #4 PREEMPT 9f79c4107f26a2d7c0978fc02b0843e16fbc2dac
Hardware name: MT6896Z/CZA (DT)
pstore: backend (ramoops) writing error (-28)
Rebooting in 15 seconds..
```

因果链：`VUFS12` 的供应商 `mt6363-regulator` 是 `=m`（.ko 在 5.10 的 ramdisk，7.3 加载不了）
⇒ `ufshci` 永远 deferred ⇒ 无 `/dev/block/*` ⇒ init 轮询 10 s 超时找不到任何分区
⇒ “Failed to mount required partitions early” ⇒ 杀 init ⇒ panic ⇒ 15 s 后自重启（这才是“40 秒”）。

---

## 4. 【历史快照】证据文件（sha256）

> **注意**：表中多数 `build-outN/` 产物已在后续轮次清理，只保留能被 §12 引用的那几份。

| 文件 | 大小 | sha256（前 16） | 说明 |
|---|---|---|---|
| `build-out2/boot_z8.img` | 16,859,136 | `4088ef48c8cbf7a5…` | binder 版（== HANDOFF 里那份） |
| `build-out3/boot_z8.img` | 16,863,232 | `94a193d229550a59…` | + watchdog 内建 |
| `build-out6/boot_z8.img` | 16,863,232 | `35892c1719bc76de…` | + XAGR（**产出 §3 证据的那一份**） |
| `build-out6/out.config` | 270,399 | `ec06f7336ac3b82c…` | 同次构建的完整配置（含 `CONFIG_XAGA_MARKER_WRITER=y`） |
| `expdb/full_after_xagr.bin` | 134,217,728 | `51df86de4ec45ac0…` | **整分区 expdb 原始转储**，XAGR 头在 `0x7E10000` |

CI 侧每次构建另有 `HEAD.txt`（记录 `run` / `commit` / `tree`）与 `SHA256SUMS.txt`，
放在对应 Release `z8-boot` 里，可回溯“某个镜像到底是哪次 run、哪个 commit、哪棵树”。

---

## 6. 【历史快照，已过期】当时的待办

> 当前状态见 §12。

1. 等 `52122977556`（patch `0005`，commit `d90901fb`）构建完成 → 同一套取证流程 → 判据：`Failed to locate of_node` 消失 → `ufshcd` 出现 → `/dev/block` / init 分区出现。
2. 若 regulator 仍注册不上：退路是让 `ufshcd-pltfrm` 把 `vcc`/`vccq` 当可选（LK 交权时这些轨已上电），或改 MFD cell 的匹配方式。
3. 若 UFS 起来但 init 仍缺分区：检查 `ueventd` 是否能读 GPT、`/dev/block/by-name` 是否生成。
4. SCPSYS 自身仍是 `drv=NONE`（未绑定驱动），需单独确认 `mtk-scpsys-mt6895` 的 probe 是否真正完成。
5. `pstore: backend (ramoops) writing error (-28)` = ENOSPC，说明 ramoops 区对 7.3 的日志量偏小；后续可调 `ramoops.console_size`（属 LK cmdline，暂不动）。

---
