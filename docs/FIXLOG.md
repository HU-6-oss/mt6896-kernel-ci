# 7.3 内核 bring-up 修复日志（iQOO Z8 / MT6896）

> **用途**：这是本阶段唯一权威的**变更台账**，每一条都必须能回答四件事：
> ① 是哪条实测证据逼出来的 ② 改了哪个提交/文件 ③ 怎么验证的 ④ 结论是否被后续推翻。
> 凡被推翻的结论**不删**，标 `【已推翻】` 并写明推翻它的证据——这是可追溯性的关键。
>
> 上游基线：`lk-forge main @ b260d17`（`fastboot boot` 已打通，见
> `HANDOFF-FROM-LK-FORGE-20261227.md`）。本阶段**只做内核侧**，全程只用 `fastboot boot`，
> 不写 `boot_a`、不碰 `lk_b`/`preloader`/LK 本体/SLTX 槽包。

---

## 目录

| 节 | 内容 | 状态 |
|---|---|---|
| [§1](#1-变更台账按时间顺序) | 变更台账（每轮改动/证据/验证/结论） | 现行 |
| [§2](#2-已推翻我在此阶段的错误结论附推翻证据) | 已推翻的结论（不删，附推翻证据） | 现行 |
| [§3](#3-历史快照-2026-12-27当时的病灶判断) | 当时的病灶判断 | **历史快照，已被 §12 取代** |
| [§4](#4-历史快照证据文件sha256) | 证据文件 sha256 | 历史快照 |
| [§5](#5-复现命令无需依赖本会话上下文) | 复现命令 | 现行 |
| [§6](#6-历史快照已过期当时的待办) | 当时的待办 | **历史快照，已过期** |
| §7 / §7.2 / §7.3 / §7.4 | 取证链路、dump 留存、刷前预检、上机时序实测 | 现行 |
| §8 / §8.1 | ufshci 依赖图与补充核对 | 现行 |
| §9 | 生成代码的转义坑 | 现行 |
| §10 | 构建加速（ccache，不放宽 out/） | 现行 |
| §11 | 取证前提：环形日志只在掉电后搬运 | 现行 |
| §12 | **里程碑：init 挂上 super/system 并继续 Android 启动** | 现行 |
| §13 | 记录约束与构建守卫 | 现行 |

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
| 13 | `a7bb2b96` | 12:41 | config: `MTK_SCPSYS=y`（`MTK_SCPSYS_PM_DOMAINS=y`） | ufshci 有 `power-domains = <&scpsys 2>` | XAGR `#11`：SCPSYS 自身 defer —— `Subsys clk get fail -517` / `mm_infra: subsys clk unavailable`（`clk-mt6895-mminfra.c` 不在 Makefile 里，该 provider 本树不存在）；~~UFS 仍 `-110`~~ **【已更正】**：`#11` 全文 1042 行里 `-110` 出现 **0** 次、`ufshcd` 也是 **0** 次——`-110` 只存在于 `#10`（`ufshcd=3`）。启用 SCPSYS 后 UFS 从"probe 超时"退化为"根本不 probe" | ⚠️ 未解决（措辞已更正，见 §2） |
| 14 | `d2d13bcd` | 12:56 | config: `CMDLINE_EXTEND` + `loglevel=4` | 环容量 56 KB（`0xE000`）已被 1042 行撑满，UFS 早期细节被挤出 | 构建 `#12`：`total` 由 54311 **反升**到 54546、`ufshcd` 仍 0 | ⚠️ **无效**：`loglevel` 只压 console，`printk` 环仍全量记录 |
| 15 | `a9547f86` + `e90ec3c6` | 13:05 / 13:11 | patch `0002`：静音 early ioremap leak 的 WARN 寄存器转储（保留检测）；并用 `diff -u` 重生成（上一版字符串转义换行导致 `unterminated macro`） | leak 每轮占约 40 行环，把 UFS probe 细节挤出去 | 构建 `#13`：feat 位 `001→000`（leak 文本消失），`total` 54546→**44637**（回收 9,909 字符 ≈18%）；`ufshcd` 仍 0 | ✅ 补丁生效、环容量已回收；UFS 未动 |
| 16 | `d386245c` + `772fdced` | 13:22 / 13:35 | config: 关 `MTK_CLK_DISABLE_UNUSED`；patch: `clk_ignore_unused` 默认开 | **`#11` 原文第 873~895 行**：`disable_unused - ufspdn_u_0_hciaes` / `ufsao_u_ao_0_{sysclk,mmpsap,umpsap,rx_clk0,rx_clk1,tx_clk}` 等 11 个 UFS 时钟被 `clk_disable_unused` 关掉 | 构建 `#14`(nodisable) / `#15`(clk_ignore_unused)：`ufshcd` 均 0，且 `#11` 起连 `-110` 都不再出现 → 无从对照 | ⏳ 假设有直接证据但**未验证**（此时 UFS 连 probe 都进不去） |
| 17 | `643d3e63` → `e1581a7d` | 13:45 → 14:00 | patch `0004`(暂): scpsys 拿不到子域时钟时 warn+跳过、不再整体 defer → **已撤回** | `#11` 第 953/954 行：`Subsys clk get fail -517`、`mm_infra: subsys clk unavailable` | 构建 `#16`：feat 位变 `010`（skipped 文本出现），随即 **oops** —— `ERR_PTR(-517)`（`0xfffffffffffffdfb`）被当成功指针解引用 → `Kernel panic: Oops` | ❌ 已撤回（把 defer 变成 oops，破坏性更大） |
| 18 | `19d7375f` + `f2aee56b` | 14:01 / 14:08 | patch `0004`(新): 给 `clk-mt6895-mminfra.c` 补 Kconfig+Makefile 编入内核，并去掉本树不存在的 `.remove = mtk_clk_simple_remove` | `clk-mt6895-mminfra.c` 在树里却**从未被构建**（这也正是它按另一版 clk 核编写、引用不存在符号的原因），导致 `mtk-scpsys` 拿不到 `mm_infra` 子域时钟而整体 defer | 构建 `#18`：`XAGA-MMINFRA: probe ret=0` 出现（feat 位 `100`）；`Subsys clk get fail` 消失 | ✅ 成立；但 SCPSYS 自身仍 `drv=NONE`（未绑定驱动），UFS 未启动 |
| 19 | `eb3ba858` | 14:19 | ci: 增量缓存只认**精确 key**（tree+configs+patches 哈希），补丁一变即全量重编 | 构建 `#17` feat[**110**]：撤回 scpsys 补丁**之后**，`Subsys clk get fail -517 (skipped)` 文本**仍在**——源码 mtime 被压到 2020，`make` 判定无需重编，陈旧 `.o` 被沿用 | 构建 `#18` feat[**100**]：skipped 文本消失、mminfra 在位、ioremap 噪音消失 → 无陈旧对象 | ✅ 成立。**判据固化**：日志里是否出现"已撤回补丁独有字符串" |
| 20 | `d90901fb` | 14:29 | patch `0005`：`mt6363-regulator` 自身 `of_node` 为 NULL 时回退到父 PMIC 的 `regulators` 子节点、按 regulator 名逐个匹配并即时 `of_node_put` | `#18` 第 807/816 行：`mt6363-mt6895-regulator: Failed to locate of_node [id: -1]`、`mt6368-regulator: Failed to locate of_node [id: -1]`。机制：MFD cell 的 `.of_compatible="mediatek,mt6363-regulator-mt6895"` 对应节点在 vivo 5.10 DTB 里不存在（容器节点名为 `regulators` 且无 compatible）⇒ `mfd_add_devices()` 匹配不到 ⇒ `config.of_node` 全 NULL ⇒ 消费者无法解析 `<&VEMC>`/`<&VUFS12>` ⇒ `ufshci` 永久 defer | 构建 `52122977556`（commit `d90901fb`）进行中 | ⏳ 待验：判据=该报错消失 → `ufshcd` 出现 → `/dev/block` / init 分区出现 |
| 21 | （纯源码核对，无提交） | — | 无改动：判定 `0005` 的前提是否成立 | ① `drivers/mfd/mfd-core.c` 的 `Failed to locate of_node` 打印在 `if (IS_ENABLED(CONFIG_OF) && parent->of_node && cell->of_compatible)` 块内 ⇒ **该行一出现就证明 `parent->of_node` 非空**；② `drivers/regulator/of_regulator.c` 的 `regulator_of_get_init_node()` 取的是 **`config->dev`**（驱动里 `config.dev = pdev->dev.parent`），按 `desc->regulators_node="regulators"` 找容器、按子节点 `regulator-compatible` 比对 `desc->of_match`；③ `mt6363-mt6895.c` 的表项名是大写 `VUFS12`（`.name=#_name`、`.of_match=of_match_ptr(#_name)`），原厂 DT 里 `regulator-compatible="VUFS12"` | 三者对得上 ⇒ regulator 链本就通，`0005` 只是改了 `pdev->dev.of_node`，而核心根本不用它 | ❌ **`0005` 前提被推翻**，属空操作；保留不影响其他功能，但别再指望它出结果 |
| 22 | `d1762f03`（另含探针 `582cd344`） | 14:47 | config: `COMMON_CLK_MT6895_{CAM,MMSYS,IMG,MDPSYS,VCODEC}` 由 `=m` 改 `=y`；补丁 `0006` 在 `platform_probe` 三个静默返回点打印、`0007` 打印 scpsys/ufshci 的供应商链路 | 解析原厂 `vendor_boot` DTS：`power-controller@1c001000` 的 `clocks` 引用 17 个 provider，其中 `cam_main_r1a`/`camsys_*`(8)、`mmsys0/1`、`imgsys_main`、`mdpsys/mdpsys1`、`vdec_gcon_base`/`vdec_soc_gcon_base` 共 12 个落在上述 5 个 `=m` 符号上 ⇒ 模块不会加载 ⇒ provider 的 `of_node` 没有驱动 ⇒ **fw_devlink 判定供应商未就绪 ⇒ 该节点连 probe 都不进**（故日志里没有任何 `mtk-scpsys` 行、`drv=NONE`）⇒ genpd 不注册 ⇒ `ufshci` 的 `power-domains = <&scpsys 2>` 永远解析不到 ⇒ 无 `/dev/block` ⇒ init 轮询 10 s 后 panic。**反证**：该节点没有 `assigned-clocks`/`power-domains`，可排除 `platform_probe` 提前返回；`ufshci` 自己的 provider 全部内建（`_PERI=y`，日志里 `112bc000`/`112b8000` 两个 syscon init 均成功），所以它唯一未满足的依赖就是那个电源域 | 构建 `52125146210` 进行中（另有 `52124906719` 是"只有探针、没有修复"的对照组） | ⏳ 待验，三级判据：①`mtk-scpsys-mt6895 ... registered` 出现，或 `XAGA-LINK scpsys` 的供应商全部 `drv!=NONE`；②`ufshcd`/SCSI 扫描出现；③`/dev/block` 与 init 分区出现，不再 `Failed to mount required partitions early` |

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
| "#13 那一版 UFS 仍报 `-110` 超时" | `#11` 全文 1042 行里 `grep -c -- "-110"` = **0**、`ufshcd` = **0**；`-110` 只出现在 `#10`（`ufshcd=3`） | **换一个构建就必须把"上一份的观测"清零重测**；把旧结论顺延到新构建号上，会凭空造出一条因果 |
| "`loglevel=4` 能给 UFS 细节腾出环空间" | 构建 `#12` 的 `total` 由 54311 **升到** 54546 | `loglevel` 只影响 console 打印级别，`printk` 环形缓冲依旧全量记录——要减环内行数只能减少 `printk` 调用本身 |
| "撤回补丁后重新构建就等于补丁已消失" | `#17` feat[**110**] 里被撤回的 scpsys 补丁文本仍在；`#18` 换精确缓存 key 后才消失 | 增量构建 + 源码 mtime 被压到 2020 ⇒ `make` 不重编。**判据只能是"日志里有没有该补丁独有字符串"**，不是"我撤回了没有" |
| "内核打印的 `#N` 可以当构建身份" | `tools/xagr_copies.py` 实测同一份 dump 里 7 份副本的 `#N` 是 `#12`~`#18`，但 `#N` 只是 localversion 自增；同一 dump 里每份副本的 **build-id**（panic 行末尾 40 位十六进制）各不相同，只有它唯一 | 认副本必须用 **build-id**；`#N` 只能当弱提示，特征位只能判断"带了哪些补丁"，都不能判断"是不是这一版" |

---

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

## 6. 【历史快照，已过期】当时的待办

> 当前状态见 §12。

1. 等 `52122977556`（patch `0005`，commit `d90901fb`）构建完成 → 同一套取证流程 → 判据：`Failed to locate of_node` 消失 → `ufshcd` 出现 → `/dev/block` / init 分区出现。
2. 若 regulator 仍注册不上：退路是让 `ufshcd-pltfrm` 把 `vcc`/`vccq` 当可选（LK 交权时这些轨已上电），或改 MFD cell 的匹配方式。
3. 若 UFS 起来但 init 仍缺分区：检查 `ueventd` 是否能读 GPT、`/dev/block/by-name` 是否生成。
4. SCPSYS 自身仍是 `drv=NONE`（未绑定驱动），需单独确认 `mtk-scpsys-mt6895` 的 probe 是否真正完成。
5. `pstore: backend (ramoops) writing error (-28)` = ENOSPC，说明 ramoops 区对 7.3 的日志量偏小；后续可调 `ramoops.console_size`（属 LK cmdline，暂不动）。

---

## 7. 取证链路（已打通，勿重复造轮子）

| 环节 | 工具/做法 | 关键坑 |
|---|---|---|
| 读分区 | `tools/expdb_pull.py`（LK 原始协议，需 `Z8_SN=<序列号>`，2~28 MB/s） | 官方 fastboot CLI 的 `fetch` 被 `max-fetch-size` 预检堵死，**不可用** |
| 读多少 | **整个 expdb**：`--offset 0 --len 0x8000000` | 只读尾部会漏掉旧副本，得出"日志没了"的错误结论 |
| 内核早期日志 | XAGR 环（`CONFIG_XAGA_MARKER_WRITER=y`，DRAM `0x7ffbf000`，正文环 @`+0x2000` 长 `0xE000`，头为 `u32 magic "XAGR"/cursor/total`） | 它扛复位，由 LK `PL_LOG_STORE` 写回 expdb；`pstore` 本身塞不下 |
| 选副本 | 先 `python tools/xagr_copies.py <dump>`：它按副本列出 **build-id**（panic 行末尾那串 40 位十六进制，如 `id=bfdceac06af9a334`），build-id 是镜像自身内容哈希，每次构建都不同，是唯一能判定"这份到底是不是本次构建"的标识 | expdb 长期保留 7 份以上历史副本；内核打印的 `7.3.0-z8+ #N` 里的 `#N` 只是 localversion 自增，会回退或重复，**不能当身份用**；`--list` 的特征位只能判断"带了哪些补丁"，不能判断"是不是这一版" |
| 提环 | `--off <偏移>` 导出指定副本，`--grep` 过滤 | — |
| 下载产物 | `tools/par_fetch.py`（32 路并行 ~533 KB/s，自带 sha256） | 单流仅 20~34 KB/s；`gh run download` 在 Windows 上会卡死；`github.com` 直链不通，只有 `api.github.com` 可用 |
| 重置基线 | 用原厂 `z8-dump/boot.img` `fastboot boot` 进一次系统 | `PL_LOG_STORE` 连续约 10 次未进系统会**暂停写 expdb**，必须靠这次进系统恢复 |

**每轮验证三件套**：①期待的新字符串出现了吗 ②构建号是多少 ③XAGR 头 `total` 变了吗（变了才说明日志内容真的换了）。

---

### 7.2 expdb 全量 dump 的留存策略（每次 128 MB，很占盘）

一份 dump 里最多只有 7 份副本，**后一次的 dump 通常是前一次的超集**。所以不要每轮都留一份。
判据不是文件时间，而是"它里面的 build-id 集合是否已被别处覆盖"：

```python
# 对每份 dump 取 build-id 集合，求并集，再看保留哪几份能覆盖全部 id
ids = {f: {build_id(c) for c in copies(f)} for f in dumps}
allids = set().union(*ids.values())
covered = set().union(*[ids[k] for k in keep])
assert allids <= covered          # 只有成立时才允许删
```

实测（2026-12-27）：17 份共 **2176 MB**，去重后全库只有 **12 个不同 build-id**；
保留 `full_loglevel` + `full_clean` + `full_after_xagr` 三份即覆盖全部 12 个，
其余 14 份都是严格子集，删除后 **2259 MB → 467 MB**。

**注意**：`full_after_xagr.bin` 是 §4 证据表里点名的文件（带 sha256），不要删；
删任何 dump 之前先跑上面的覆盖性断言。

### 7.3 刷机前预检（能省掉一整轮上机）

Release `z8-boot` 里除了 `boot_z8.img`，还发布 `out.config`（270 KB）与 `HEAD.txt`。
它们够小、可稳定下载，**在发车之前**就能确认三件事：

```bash
gh release download z8-boot --repo MengWanYu/mt6896-kernel-ci --pattern out.config -D .work/rel --clobber
gh release download z8-boot --repo MengWanYu/mt6896-kernel-ci --pattern HEAD.txt  -D .work/rel --clobber
cat .work/rel/HEAD.txt                      # run / commit / tree / kernel
grep -E "CONFIG_COMMON_CLK_MT6895_|CONFIG_MTK_SCPSYS=" .work/rel/out.config
```

判据：本次改动涉及的符号是否真的落了地。若符号没变，**不要发车**——省一次刷机 + 一次 dump。

实测（`d90901fb`，run 52122977556 的 Release）确认了根因前提：

```
CONFIG_COMMON_CLK_MT6895_CAM=m    CONFIG_COMMON_CLK_MT6895_MMSYS=m
CONFIG_COMMON_CLK_MT6895_IMG=m    CONFIG_COMMON_CLK_MT6895_MDPSYS=m
CONFIG_COMMON_CLK_MT6895_VCODEC=m CONFIG_COMMON_CLK_MT6895_MMINFRA=y
CONFIG_MTK_SCPSYS=y
```

这是**当前构建谱系**的真实取值（不再依赖本地旧的 `build-outT/out.config`）。
`=m` 的驱动不会进 vmlinux，也就没有驱动去绑那 12 个 provider 节点。

注：`System.map`（7 MB）在当前网络下直连下载会超时，不作为常规预检项。

### 7.4 上机时序实测（2026-12-27）

| 转换 | 实测耗时 | 脚本里给的余量 | 结论 |
|---|---|---|---|
| `adb reboot bootloader` → `fastboot devices` 能看到设备 | **18 s** | 20 s | 余量只有 2 s，太薄；建议 ≥30 s |
| `fastboot boot <img>` 发出 → `Booting OKAY` | 2~3 s（含 16 MB 传输） | 45 s timeout | 富余 |
| `fastboot boot` 后 → `adb devices` 上线 | 12 s（原厂系统） | 60 s 循环 | 富余 |

**教训**：`adb reboot bootloader` 后的等待不能照抄"20 秒应该够了"，要实测。
若那一步拿到空的 `fastboot devices`，`expdb_pull.py` 会因为 `Z8_SN` 为空而静默回落到
AEE 序列号 `0123456789ABCDEF`，pull 失败但不报错 —— 这时用 `.work/repull.sh <tag>` 补救。

---

## 8. `ufshci@112b0000` 的完整依赖图（原厂 DTS 解析 + 配置核对，2026-12-27）

`ufshci` 要进 probe，下面每一项的 provider 都必须**有驱动且是内建**（模块在 7.3 上根本加载不了）。
fw_devlink 会把任一未就绪的供应商变成"设备根本不被 probe"，而且**一行日志都不留**。

| 依赖 | provider 节点 | 其 compatible | 驱动配置符号 | 状态 |
|---|---|---|---|---|
| clocks ×6（phy_tx_sym/phy_rx_sym0/1/unipro_sys/unipro_sap/phy_sap） | `soc/syscon@112b8000` | `mediatek,mt6895-ufs_ao_config` | `COMMON_CLK_MT6895_PERI=y` | ✅ 日志中 `112b8000 syscon init` 成功 |
| clocks ×2（ufs_ck/ufs_fde_ck） | `soc/syscon@112bc000` | `mediatek,mt6895-ufs_pdn_cfg` | `COMMON_CLK_MT6895_PERI=y` | ✅ 日志中 `112bc000 syscon init` 成功 |
| clocks ×2（ufs_fde/ufs） | `soc/syscon@10000000` | `mediatek,mt6895-topckgen` | `COMMON_CLK_MT6895=y` | ✅ |
| resets ×2 | `syscon@112b8000/reset-controller`、`syscon@112bc000/reset-controller` | `ti,syscon-reset` | `RESET_TI_SYSCON=y` | ✅ |
| `vcc-supply` | `spmi@1c804000/pmic@4/regulators/VEMC` | — | `MFD_MTK_SPMI_PMIC=y` + `REGULATOR_MT6363=y` | ✅ |
| `vccq-supply` | `spmi@1c804000/pmic@4/regulators/VUFS12` | — | 同上 | ✅ |
| `power-domains = <0x4 0x2>` | `soc/power-controller@1c001000` | `mediatek,mt6895-scpsys` | `MTK_SCPSYS=y`，但它自己的 17 个时钟 provider 里有 12 个是 `=m` | ⚠️ **唯一的缺口**，`d1762f03` 在修 |

**这张表怎么用**：以后再遇到"某设备一行日志都没有"，先照这个格式把它的 `clocks`/`resets`/`power-domains`/`*-supply` 逐项解析出 provider，
再核对 provider 的驱动符号是不是 `=y`。**不必先去怀疑 probe 里的代码逻辑**——被 fw_devlink 挡住时根本进不到那里。

### 8.1 补充核对（同一轮完成，避免以后重复查）

| 问题 | 查法 | 结论 |
|---|---|---|
| 原厂为什么用 `=m` 也没事？ | `adb shell ls /sys/bus/platform/drivers/mtk-scpsys-mt6895/` → `module -> ../../../../module/mtk_scpsys_mt6895`，且 `1c001000.power-controller` 已绑定 | 原厂是**靠 userspace 加载模块**把它拉起来的；我们这套 7.3 启动路径没有那个加载器，所以 `=m` 等于永不加载。这条实机观察是整条因果链的直接印证 |
| `mt6895-mminfra_config` 被 `clk-mt6895-mmsys.c` 与 `clk-mt6895-mminfra.c` 同时声明，会抢节点吗？ | 对比两份文件的时钟表 | **不会**。两份都是同样 4 个 gate：`GCE_D(0) / GCE_M(1) / SMI(2) / GCE_26M(3)`，DT 用 `<0x6 0x2>` 即 index 2 = `mminfra_smi`，谁先绑上结果一致 |
| UFS 有没有独立的 PHY 节点？ | 在整份 vendor DTS 里搜 `ufs-phy` / `ufsphy` | **零命中**，PHY 内嵌在 `ufshci@112b0000` 里，不存在第二个 provider；依赖面因此是闭合的 |
| scpsys 的 17 个 provider 分别归哪个驱动文件？ | 拉取各 `clk-mt6895-*.c` 的 compatible 列表比对 | `clk-mt6895.c`→topckgen；`-cam.c`→cam_main_r1a + camsys_*（8）；`-img.c`→imgsys_main；`-mmsys.c`→mmsys0/1 + mminfra_config；`-mdpsys.c`→mdpsys/mdpsys1；`-vcodec.c`→vdec_{soc_,}gcon_base。合计 **17/17 全覆盖** |
| 改 `=y` 会不会撞上 0004 那次的不存在符号？ | 逐个 grep `mtk_clk_simple_remove` | 只有 `clk-mt6895-mminfra.c` 引用（0004 已处理），cam/mmsys/img/mdpsys/vcodec **均为 0**，不会链接失败 |
| 我们追加的 `=y` 会不会被覆盖或降级？ | 读 CI 的 `merge_config.sh` 调用顺序与各符号的 Kconfig 依赖 | `z8_minimal.config` 排在**最后**，同名取最后值；5 个符号都只 `depends on COMMON_CLK_MT6895`（已是 `=y`），不会被降级 |

| 打通 UFS 之后，init 挂 super 还需要什么？ | 从 `d90901fb` 的 `out.config` 逐项核对 | 全部已内建：`SCSI=y` `SCSI_UFSHCD=y` `SCSI_UFS_MEDIATEK=y`；`BLK_DEV_DM=y` `DM_VERITY=y` `DM_SNAPSHOT=y`（dm-linear 无条件编进 dm-mod）；`F2FS_FS=y` `EXT4_FS=y`；`EFI_PARTITION=y`（GPT）；`BLK_DEV_INITRD=y` `BLK_DEV_RAM=y`；`ANDROID_BINDERFS=y`。**结论：卡点只在设备侧（scpsys→genpd→UFS probe→link start），不是配置缺件** |

| 这棵树 `fw_devlink` 到底开没开？ | `drivers/base/core.c` 里找默认值 | `static u32 fw_devlink_flags = FW_DEVLINK_FLAGS_RPM;`（第 1727 行），`FW_DEVLINK_FLAGS_ON` 的定义里含 `DL_FLAG_AUTOPROBE_CONSUMER` —— 这就是"供应商没就绪就不 probe 消费者"的开关，`RPM` 只是再或上 `DL_FLAG_PM_RUNTIME` ⇒ **默认 ON**；而 `early_param("fw_devlink", ...)` 只有显式传参才会改，原厂 cmdline 里没有该参数、我们的 `CONFIG_CMDLINE` 也只追加了 `loglevel=4`，**没有被覆盖**。所以"供应商没驱动 → 消费者不被 probe"在这棵树上成立；这也解释了 #18 里连 `Subsys clk get fail` 这条 `dev_notice` 都没有 —— 不是日志级别压掉了（同级的 `SCSI subsystem initialized` 在日志里），而是 scpsys 根本没进 probe |

| "`super` 读不了（open ENXIO），所以挂不上动态分区" | 同一份日志里实际有
`Created logical partition cust_a on device /dev/block/dm-2` +
`erofs (device dm-2): mounted with root inode @ nid 39`（vgc_a/dm-3 同样成功）——
`cust_a`/`vgc_a` 正是从 super 映射出来的逻辑分区，说明 liblp 读 super 是成功的 |
尾部那条 ENXIO 属**另一条路径**的失败。**又一次"读尾部日志得出错误因果"**：
环回绕后只剩最后 56 KB，先看到的失败未必是根因；报判据前要先确认 total 是否回绕 |

**判据工具**：`tools/xagr_verdict.py <dump>` 直接按三级判据给 PASS/FAIL，并带反证位
（`drv=NONE`、`Failed to mount required partitions early` 等），避免"没有日志"被误读成"失败"或"没跑到"。

---

## 9. 生成代码/补丁时的转义坑（2026-12-27，已实测踩到）

**现象**：补丁 `0006` 让整个内核编译失败：

```
drivers/base/platform.c:1515: error: expected expression
  dev_err(_dev, "XAGA-PLAT: of_clk_set_defaults failed %d
                                                 ^ 缺 \n"
drivers/base/platform.c:1525: error: unterminated function-like macro invocation
```

**原因**：在 bash 里用 `python - <<'PY'` 生成含 C 字符串的源文件时，`\n` 会经过
**JSON（工具参数）→ shell → python 字符串字面量** 三层转义，最终变成**真实换行**，
于是 C 字符串跨行、"unterminated"。

同一个提交里的 `0007` 没有中招，因为它是用 `write_file` 直接写入文件的，少一层转义。

**判据（提交前必做）**：对所有新增的含反斜杠的行，用 python 打 `repr` 逐行核对——

```bash
python -c "
for i,l in enumerate(open('patches/xxx.patch',encoding='utf-8'),1):
    if 'XAGA-' in l: print(i, repr(l))
"
```

- 正确：`'+...%d\n\", tag,\n'`  ← 内容里是**一个反斜杠**加 `n`
- 错误：`'+...failed %d\n'`      ← `\n` 是**真实换行**，字符串必然被截断

**规则**：凡是需要写反斜杠（`\n`、`\t`、`%pOF` 之外的转义）到文件里，一律用
`write_file` 直写；若必须用 shell，则改用 python 的 `chr(92)+'n'` 或从文件读入模板，
不要再叠加转义层。

## 10. 构建加速：为什么加 ccache 而不是放宽 `out/` 缓存

**现象**：每一轮都要全量重编（约 20 分钟），即使只改了一个补丁或一个配置符号。

**原因**：`z8-fast.yml` 的 `out/` 缓存 key 是

```yaml
z8out-${{ steps.tree.outputs.sha }}-${{ hashFiles('configs/**', 'patches/**') }}
```

而且**刻意没有 `restore-keys`**。所以 `patches/` 或 `configs/` 任一改动 → key 变 → miss → 全量。

**为什么不能简单放宽 `restore-keys`**（这条很容易被后人重新尝试）：

流程顺序是「压平 mtime（全树 → 2020）→ 恢复 out/ → 应用补丁」。被**应用**的补丁没问题
（文件 mtime 变新 → 重编）；但被**撤回**的补丁会让源文件回到 pristine，mtime 仍是 2020，
而缓存里的 `.o` 是"打补丁时"编的、还更新 —— make 判定无需重编，于是**旧行为复活**。
这正是 `#17` 观测到的现象。
放宽 key 的代价不是构建失败，而是**静默产出错误的内核**，比失败更糟。

**采用的办法**：加 ccache。它按**预处理后的内容哈希**命中，与 mtime 完全无关：

- `恢复 ccache`：key `<tree_sha>-<run_id>`，`restore-keys` 只放宽到同一棵树；
- `ccache 是否可用`：没有 ccache 时自动退回普通编译（只慢不错）；
- `CC`/`HOSTCC` 前置 `ccache`，`CCACHE_COMPILERCHECK=content`、`CCACHE_MAXSIZE=3G`、`CCACHE_NOHASHDIR=1`；
- 编译后 `ccache -s` 便于核对命中率；key 带 `run_id` 避免每次改动新增缓存撞 10 GB 上限。

**如何验证收益**：下一次构建后看日志里的 `ccache -s` 命中率，以及「编译 Image.gz」这一步的耗时。

**顺带修掉的相关缺陷**：`tools/xagr_copies.py` 与 `tools/xagr_verdict.py` 原本按线性读环形缓冲，
一旦日志超过 56 KB 回绕就会读到乱序内容（把"没看到某行"误判成"没发生某件事"）。
已改为按 `cursor` 回绕取正文，并在未回绕的旧 dump 上回归验证输出逐字一致。


---

## 11. 取证前提：环形日志只在**掉电冷启动**后才被搬进 expdb（2026-12-28 实测）

这一条是整轮取证最容易误判的地方，单独记。

**现象**：连续 `fastboot boot` 六七次（内核都跑起来了），expdb 里始终没有新副本，
一度被我判断成"`PL_LOG_STORE` 暂停写"。但拉两次 dump 做比对，哈希是变的——
LK 自己的日志一直在写，只是**不搬内核的 XAGR 环**。

**实测出的规则**：

| 操作序列 | 结果 |
|---|---|
| `fastboot boot` → 内核 panic/挂死 →（LK 自行复位）→ 再 `fastboot boot` | **不产生新副本** |
| `fastboot boot` → 卡住 → **长按电源 10 秒掉电** → 再上电 | **产生新副本** |

原因：搬运动作在 preloader 阶段（`early_save_pllog`，`PL` = preloader）。
`fastboot boot` 这条路径里 LK 自己复位、preloader 根本没重跑，所以永远等不到。
另有一条旁证：`reboot count 0x2`——离文档说的"连续 10 次暂停"阈值差得远，
所以"停写"那个解释从一开始就不成立。

**干净的单次取证手法**（推荐）：

```
fastboot erase expdb          # 只清日志分区，实测前 1MB 全零、XAGR 计数 0
fastboot boot <img>           # 一次启动
<长按电源 10 秒>              # 掉电，触发 preloader 搬运
python tools/expdb_pull.py expdb <out>.bin --offset 0 --len 0x8000000
python tools/xagr_copies.py <out>.bin
```

这样库里只会有一份记录（`XAGR 计数 = 1`），归属没有歧义，不需要靠 build-id 排除历史。

**附带结论**：环形总容量 `XAGA_MRDUMP_SZ = 0x10000`（头 0x2000 + 环 0xE000），
**没有余量可扩**。一次启动实测写出 157087 字节，是环容量的 2.7 倍，所以早期日志必然丢。
要保住早期内容只能减少日志量（例如在 writer 里过滤 `init:`/`libprocessgroup:` 刷屏行），
加环这条路是不通的。


---

## 12. 里程碑：init 挂上 super/system 并继续 Android 启动（2026-12-28 实测）

**判据（`tools/xagr_verdict.py` 输出，三级全过）**

```
① 电源域: XAGA-SCPSYS: registered 40 power domains
          XAGA-LINK scpsys: dev=1c001000.power-controller drv=mtk-scpsys-mt6895
② UFS:    XAGA-LINK ufshci: dev=112b0000.ufshci drv=ufshcd-mtk
          scsi host0
③ 分区:   /dev/block 出现，init: Running vmount verify partition
==> 三级全过
```

**关键日志（expdb/full_fnb3.bin，XAGR @0x7E76000，total=77930）**

```
erofs (device dm-0/dm-1/dm-10/dm-11/dm-12/dm-13/dm-14): mounted with root inode
EXT4-fs (sdc15): mounted filesystem bdb22af4-… r/w
init: Running vmount verify partitions start
init: [libfs_avb] AVB VERSION1
vold: Vold 3.0 (the awakening) firing up
recovery: Starting recovery  → 出现 0 次
```

即：`super` 的动态分区被 liblp 映射成 dm、9 个逻辑分区 erofs 挂载成功、userdata 以 EXT4 r/w 挂上、
AVB/dm-verity 校验跑通、vold 起来。**"init 找不到分区就 panic" 的阶段彻底结束。**

**怎么从 recovery 循环跳出来的**：`misc` 里原本躺着
`boot-recovery` + `recovery --wipe_data --reason=fs_mgr_mount_all|others|0_0_0`（备份 `expdb/misc_now.bin`，
sha256 `e9e3778a…`）。`force_normal_boot=1` 绕不过它（它只影响按 bootreason 判定的那条路）。
经用户授权 `fastboot erase misc` 后（回读前 4 KB 全零），下一次启动才走到正常路径。

**新的边界（不是内核问题）**：正常启动最后停在

```
vdc: Command: cryptfs mountFstab /dev/block/by-name/userdata /data false  Failed: Status(-8, EX_SERVICE_SPECIFIC)
reboot: Restarting system with command 'recovery'
```

`/data` 的 FBE 挂载失败，init 自己 `reboot recovery`。内核侧该有的全在：
`DM_DEFAULT_KEY` / `DM_CRYPT` / `FS_ENCRYPTION` / `FS_ENCRYPTION_INLINE_CRYPT` /
`BLK_INLINE_ENCRYPTION` / `SCSI_UFS_CRYPTO` / `CRYPTO_XTS` / `KEYS` 全部 `=y`。
缺的是 keymaster/keymint（Trustonic TEE HAL）——属于 vendor 模块，与 FIXLOG §10.3 的结论一致。

**取证规则的修正**：`fastboot boot` 之后**无论 panic 还是卡死，都不会写 pllog/XAGR**；
只有上电（preloader）才会。实测：连续两次 boot 后 dump 的时间戳上限与 recovery 次数完全不变。


---

## 13. 记录约束与构建守卫（2026-12-28，落到 AGENTS.md §2.7/§2.8/§2.1）

过去七次翻车里，**只有一次（`#17` 陈旧 `.o`）与构建缓存有关**；其余六次都是取证或
"动手前没核对"的问题。所以这轮补的不是构建，而是**让结论可机器复核**。

### 13.1 证据锚点三元组（AGENTS.md §2.7）

凡引用内核日志的结论，必须写成 `(dump sha256 前16位, XAGR 偏移, total)`，例如
`(17f41d8b…, 0x7E76000, 77930)`。

原因：`#N` 会因缓存复用重复、expdb 长期保留 7 份以上历史副本。此前两次误判
（`#N` 认错副本、把旧 pllog 当新日志）都是因为结论没绑锚点。

### 13.2 判不了就标 SKIP（AGENTS.md §2.8）

环形区回绕（`total > 0xE000`）后早期日志必然丢失，`tools/xagr_verdict.py` 会把对应判据标 `SKIP`。
**SKIP ≠ FAIL**，报告必须原样引用；不许把"日志被覆盖"写成"功能回退"。

### 13.3 构建守卫（AGENTS.md §2.1）

- `out/` 保持精确 key，**禁止加宽泛 restore-keys**（压平 mtime 下会静默复用旧 `.o`）；
- 加速只走 ccache（内容寻址）；
- 两道守卫：
  1. **产物哈希必须变**——已加工作流步骤「产物指纹（守卫用）」，把
     `configs+patches` 输入指纹与 `Image.gz` sha256 写进 job summary，供逐版比对；
  2. **补丁文件集确定性复编**——把 `patches/*.patch` 的 `+++ b/` 路径对应 `.o` 删掉、
     `CCACHE_DISABLE=1` 重编后比对 sha256。**必须确定性采样**：随机 50/18000 只有 0.3% 命中率，
     防不住 `#17`。此条已在 AGENTS.md 强制，脚本待补。

### 13.4 诚实的边界

这套守卫能挡住"完全没生效"和"补丁文件陈旧"，**挡不住 `0005` 那类"用假设代替核对"**——
那只能靠纪律：写代码前先找一个能推翻它的观测。
