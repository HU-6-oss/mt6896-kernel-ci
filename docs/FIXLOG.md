# 7.3 内核 bring-up 修复日志（iQOO Z8 / MT6896）

> **用途**：这是本阶段唯一权威的**变更台账**，每一条都必须能回答四件事：
> ① 是哪条实测证据逼出来的 ② 改了哪个提交/文件 ③ 怎么验证的 ④ 结论是否被后续推翻。
> 凡被推翻的结论**不删**，标 `【已推翻】` 并写明推翻它的证据——这是可追溯性的关键。
>
> 上游基线：`lk-forge main @ b260d17`（`fastboot boot` 已打通，见
> `HANDOFF-FROM-LK-FORGE-20261227.md`）。本阶段**只做内核侧**，全程只用 `fastboot boot`，
> 不写 `boot_a`、不碰 `lk_b`/`preloader`/LK 本体/SLTX 槽包。

---

## 1. 变更台账（按时间顺序）

| # | 提交 | 时间(UTC) | 改动 | 证据来源 | 验证结果 | 结论 |
|---|---|---|---|---|---|---|
| 1 | `ebef9f13` | 04:40 | config: `ANDROID_BINDER_IPC/BINDERFS/DEVICES` =y | expdb pstore 第 29.20 s：`servicemanager: ... //dev/binder failed ... Terminating` | 后续 XAGR 日志显示 servicemanager 该错误消失（init 已能跑） | ✅ 成立 |
| 2 | `f078a5c3` | 11:05 | config: `MEDIATEK_WATCHDOG` m→y | 原配置 `=m`，模块在原厂 5.10 ramdisk 里、7.3 加载不了 | `fastboot boot` 后复位时刻 **仍为 41~43 s，一分未变** | ❌ **无效**（见 §2 推翻） |
| 3 | `c35a2741` | 11:13 | debug: `# CONFIG_RANDOMIZE_BASE is not set` | 假设 KASLR 重定位撞上 RAM 启动新增的 96 MiB 保留块 | 该构建被取消（低价值）；日志后来证明 KASLR 正常：`Kernel Offset: 0x1ddd400000` | ❌ **无效**，已由 #4 撤回 |
| 4 | `e8b45cd9` | 11:22 | config: `XAGA_MARKER_WRITER` =y；撤回 #3 | 树内 `drivers/misc/Kconfig` 自述：把 printk 镜像进 log_store 保留区 `0x7ffbf000` 的 XAGR 环，扛 AP 看门狗复位，由 LK `PL_LOG_STORE` 恢复进 expdb | **成功**：expdb 内 `0x7E10000` 出现 `XAGR` 头（`cursor=total=49536`），解出 **971 行**内核日志 | ✅ **关键突破** |
| 5 | `e48dcbcd` | 11:41 | config: `REGULATOR_MT6363/MT6368/MT6315/RT5133` m→y | 见 #4 日志：`ufshci: deferred probe pending: wait for supplier .../regulators/VUFS12`，随后 init 找不到任何分区 → 杀 init → panic | 待构建验证 | ⏳ 待验 |
| 6 | `52103120332`（构建） | 11:47 | — | #5 触发 | **编译失败**：`ld.lld: error: undefined symbol: devm_extdev_io_device_register`，`>>> referenced by rt5133-regulator.c:535` | ❌ 把 RT5133 一起内建是越界 |
| 7 | `f9a98de5` | 11:50 | config: 撤回 `REGULATOR_RT5133=y`，保留 MT6363/MT6368/MT6315 | #6：RT5133 依赖 extdev 供应商；UFS 只需 mt6363 的 `VUFS12` | 待验证 | ⏳ |
| 8 | `52104508781`（构建） | 12:00 | config: `DM_LINEAR/DM_ZERO`（上一轮） | 预判 super 需要 dm-linear | 实测：`CONFIG_DM_LINEAR` **不存在**（该树 dm-linear.o 无条件编进 dm-mod）；MT6368 仍是 `=m`（`depends on MFD_MTK_SPMI_PMIC=m`） | ⚠️ 无效项已识别 |
| 9 | （实测） | 12:03 | — | 用 #8 的镜像 `fastboot boot` | UFS **仍 deferred**；XAGR 显示 `spmi-mtk 1c804000.spmi: [PMIF]:failed to get clock: -2` | ❌ regulator 只是下游症状 |
| 10 | `a2ceaabd` | 12:06 | patch `0002-spmi-optional-vlp-clocks.patch`：`of_clk_get_by_name` 失败改为 warn+跳过并压缩数组；工作流改为遍历 `patches/0*.patch` | #9 的 `-2`：这棵树**没有 mt6895 的 `vlp_cksys` 时钟 provider**（只有 `clk-mt8196-vlpckgen.c`），而 vivo 5.10 DT 的 `spmi@1c804000` 把三个 `vlp_*_clk_mux` 指向 `syscon@1c013000`（`mediatek,mt6895-vlp_cksys`） | 构建中（`52105941803`）；判据=不再有 `failed to get clock: -2`、`VUFS12` 出现、`/dev/block` 出现 | ⏳ |
| 11 | `11dd8229` | 12:20 | config: `MFD_MTK_SPMI_PMIC=y` | `mt6363` 从未实例化（MFD 是 =m） | XAGR `#9`：`mt6363-auxadc/-efuse/-consys/-mt6895-regulator` 全部出现；UFS 等待对象从 `VUFS12` 变为 `112bc000.syscon` | ✅ 成立 |
| 12 | `75c4da10` | 12:32 | config: `COMMON_CLK_MT6895_PERI=y` | `syscon@112bc000` 的驱动就是 `clk-mt6895-peri.c`（`.compatible="mediatek,mt6895-ufs_pdn_cfg"`），=m 时节点无人绑定 | XAGR `#10`：`112bc000/112b8000 syscon init begin/end` 均成功；UFS 首次真正 probe，但 `failed with error -110`(ETIMEDOUT) | ✅ 成立（卡点前移） |
| 13 | `a7bb2b96` | 12:41 | config: `MTK_SCPSYS=y`（`MTK_SCPSYS_PM_DOMAINS=y`） | ufshci 有 `power-domains = <&scpsys 2>` | XAGR `#11`：SCPSYS 自身 defer —— `Subsys clk get fail -517` / `mm_infra: subsys clk unavailable`（`clk-mt6895-mminfra.c` 不在 Makefile 里，该 provider 本树不存在）；UFS 仍 `-110` | ⚠️ 未解决 |

---

## 2. 【已推翻】我在此阶段的错误结论（附推翻证据）

| 曾经的结论 | 推翻它的证据 | 教训 |
|---|---|---|
| “卡在 `device_initcall` 之前、`setup_arch` 极早期” | XAGR 日志显示内核跑完整个初始化并进入 userspace `init` | **没有日志就不要下“早期/后期”的判断**；“复位时间不变”不能推出“卡在某层之前” |
| “`vendor_boot` 128 MiB 分配把 LK 堆打爆，需要改 staging” | 修好后 `heap_grow` 消失，且 LK 侧 `[AVB] avb_ret = 0`；真因是**裸镜像缺 AVB footer**（见 HANDOFF §3） | 环形缓冲的旧记录会被当成新日志——按锚点定位，不以文件末尾为准 |
| “`POLICY.boot_ticket=1` 是放行 AVB” | HANDOFF §3：`boot_ticket` 只供 `smart_fbgate` 判断重启后是否跳过强制 fastboot，与 AVB 无关 | 机制名相近 ≠ 机制相同，要看代码 |
| “KASLR 重定位撞保留块” | 日志 `Kernel Offset: 0x1ddd400000`，KASLR 正常工作 | — |
| “40 秒是 TOPRGU 硬件看门狗” | XAGR 日志结尾 `Kernel panic - not syncing: Attempted to kill init` + `Rebooting in 15 seconds..` | 计时吻合 ≠ 因果成立 |
| “这次走了全量重编 / 缓存失效” | `52103120332` 分步耗时：恢复缓存 18 s（`out` = **2.2 G**）、编译 `Image.gz` **仅 23 s**（`52101001279` 为 48 s）；慢的是“释放磁盘 197 s + 取树 104 s”与排队 | 看**分步耗时**而非总时长；`cache-hit=false` 只代表精确 key 未命中，前缀 restore-keys 仍能恢复（`du -sh out` 才是证据） |
| “`spmi-mtk-pmif.c` 是生效的 SPMI 驱动，补它就能修 SPMI 时钟” | 打补丁后我加的 `clock %s unavailable` **出现 0 次**；真正的消息 `[PMIF]:failed to get clock: -2` 来自 `spmi-mtk-pmif-core.c`，且是 `dev_notice`（不致命），`spmi spmi-0:` 本来就注册成功 | 判据必须是“日志里出现我预期的行”；没有就是没生效 |
| “`CONFIG_DM_LINEAR` 缺失导致 super 挂不上” | `drivers/md/Makefile`：`dm-mod-y += … dm-linear.o`，dm-linear **无条件**编进 dm-mod；该树根本没有 `CONFIG_DM_LINEAR` 符号，我写的那行被 kconfig 静默丢弃 | 加配置前先在树里确认符号存在（`grep -n "config X" */Kconfig`），否则等于往空处写 |

---

## 3. 当前真病灶（截至 #5 提交）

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

## 4. 证据文件（sha256，可独立复核）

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

## 5. 复现命令（无需依赖本会话上下文）

```bash
# 1) 取指定构建产物（并发分块，约 30 s；带 sha256 校验）
python tools/par_fetch.py z8-boot boot_z8.img build-out6
python tools/par_fetch.py z8-boot out.config  build-out6

# 2) 冷启动进 LK fastboot（boot 命令只在冷启动注册）
adb reboot bootloader

# 3) RAM 启动 7.3（不写 boot_a）
fastboot boot build-out6/boot_z8.img

# 4) 等 ~45 s（panic + 15 s 重启）后取整分区日志并解 XAGR 环
python tools/expdb_pull.py expdb expdb/full.bin --len 0x8000000 --quiet
python tools/xagr_parse.py expdb/full.bin
```

---

## 6. 待办

1. 等 #5（PMIC regulator 内建）构建完成 → 同一套取证流程 → 看 `ufshci` 是否不再 deferred、`init` 是否找到分区。
2. 若 UFS 起来但 init 仍缺分区：检查 `ueventd` 是否能读 GPT、`/dev/block/by-name` 是否生成。
3. `pstore: backend (ramoops) writing error (-28)` = ENOSPC，说明 ramoops 区对 7.3 的日志量偏小；后续可调 `ramoops.console_size`（属 LK cmdline，暂不动）。
