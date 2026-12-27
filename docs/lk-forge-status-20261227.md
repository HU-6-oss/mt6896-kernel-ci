# lk-forge / iQOO Z8 `fastboot boot` 现状记录（2026-12-27，供独立审查）

> ⚠️ **本文档 §12 / §13 的结论已被推翻**（2026-12-27 19:40 之后，靠 XAGR 环日志）。
> 7.3 并非“卡在 device_initcall 之前”，而是跑完内核初始化进入 userspace `init`，
> 因 UFS 等不到 `VUFS12` regulator 而找不到分区、杀 init、panic。
> **最新且唯一权威的变更台账见 [`FIXLOG-20261227-7.3-bringup.md`](./FIXLOG-20261227-7.3-bringup.md)**，
> 该文件含“已推翻结论 + 推翻它的证据”对照表。本文其余章节（LK 侧能力、sha 对照、
> 操作事实、工具坑）仍然有效。

> 本文记录**事实与原始证据**，不做方案推荐。凡推断标【推断】，凡未独立证实标【未证】。
> 标注来源：**【我实测】** = 我在本机/本设备上执行并取得的输出；**【他人报告】** = 另一 agent 的提交/文档/口头结论，我未逐项复核。

---

## 0. 最终状态（**已生效，冷启动可用**）

| 项 | 状态 | 来源 |
|---|---|---|
| `fastboot boot` 冷启动后直接可用（零热加载） | **是** | 【他人报告】+【我实测】佐证 |
| Android 已起来 | **是**：`sys.boot_completed=1`、`ro.build.version.release=15`、`ro.product.model=V2314DA`、`uname -r=5.10.246-android12-9-gcfd3430d0090-dirty` | 【我实测】（`adb devices` 显示设备在线，不在 fastboot） |
| 这次是从 RAM 启动而非 flash | **是**（推论）：`boot_a` 里是 `kernel_size=15,365,687` 的 7.3 内核，它起不到 Android；而当前跑的是 5.10 原厂内核 ⇒ 只可能来自 RAM | 【我实测】+【推断】 |
| 工作槽镜区已落盘、全量回读核对通过（SHA-256 `4ffe8c2a…`） | 是 | 【他人报告】，**我未能独立回读**（设备已在 Android，无 fastboot 通道） |
| `verify_mtk_image --all` 4/4 VALID | 是 | 【他人报告】 |
| 保留原机私有叠加层与强制 fastboot 门；未动 `lk_b` 与 `preloader` | 是 | 【他人报告】 |
| 全程未改写 `boot_a` | 是 | 【他人报告】；我最后一次回读（约 13:0x）时 `boot_a` 仍是 7.3，之后未再改写的动作由我执行过 |

**相关提交**（`git log`，均为 2026-12-27）：

```
56f396f 17:01  fix: mirror 32 B miniheap header before mblock stage_va for boot_linux_fdt free()
e274416 16:34  fix: preserve dputc_cb in fastboot boot dispatch and stage boot via mblock + AvbOps
```

改动文件：`core/fbui_pro.py`（+180 行）、`core/v24_patches.py`（+26）、`verify/emu_fbboot.py`、`verify/emu_fbboot_avb.py`（+312 后又被 +53 修订）、`verify/run_all.py`、以及两份 `FIX-20261227-fbboot-dispatch*.md`。

---

## 1. 权威根因（**取代本文后面所有我的推断**）

摘自 `docs/archive/FIX-20261227-fbboot-dispatch.md`（【他人报告】，与我实测日志完全吻合）：

- LK 整块 PMM arena = **352 MiB**（`pmm_arena_t @ 0xffff0000800B4168`，size `0x16000000`）。
- `fastboot_entry`（`0xffff000080005874`）用 `malloc(0x8000000)` —— **128 MiB，来自 LK 堆，不是 mblock** —— 作为 `download_base`。
- `cmd_continue` 会先调 `notify_boot_linux()`，**之后** `fastboot_entry` 才释放 `download_base`。
- `avb_slot_verify` 在这块仍然活着的 128 MiB 之上还要装载 `boot_a`（96 MiB）+ `vendor_boot_a`（128 MiB）：
  `128 + 96 + 128 = 352 MiB` = **正好吃满整个 arena**，LK 自身零 headroom。
- 因此 `vendor_boot_a` 的 `heap_grow(0x8001000)` 必然失败 —— **即使零拷贝也一样**。

**修法**：`core/fbui_pro.py` 改为用 `mblock_alloc` + `vmm_alloc_physical` 把 boot 镜像**放到 PMM 之外**，并 hook `AvbOps->get_preloaded_partition`（+0x20），让 `load_full_partition` 对 `boot*` 跳过 `avb_malloc(96 MiB)` —— 腾出 96 MiB headroom，同时把缓冲与 `download_base` 隔离。`56f396f` 再补：在 mblock `stage_va` 前镜像 32 B miniheap 头，供 `boot_linux_fdt` 的 `free()` 使用。

**这条根因直接解释了本文 §6 里的全部现象**，也说明我下面这条路线只是必要条件、远不充分。

---

## 2. 我在本次工作中做过的改动（**已被 e274416 部分取代**）

| 改动 | 当前状态 |
|---|---|
| `core/fbui_pro.py`：`evt_fastboot_boot` 内删除 `memalign+copy`，改零拷贝（`mov x23, x21`） | `e274416` 已改为 mblock + AvbOps 方案；我的 `ZERO-COPY` 注释与写法**已不在树上**（`grep -c ZERO-COPY core/fbui_pro.py` = 0） |
| 新增 `verify/emu_fbboot_avb.py`（执行级门禁：Unicorn 真跑产物字节，断言路径上 `memalign` 调用为 0、状态槽为 `(dl_base, dl_size)`、基址内容 `ANDROID!`） | **被采纳并扩写**到 312 行（`e274416`），后又被 `56f396f` 修订 53 行 |
| `verify/run_all.py` 注册第 7 项门禁 | 保留（`e274416` 亦改动该文件） |
| 常量 `FB_BOOT_COPY_MAX = 0x1600000`（cap 阶段引入） | 零拷贝后不再参与执行；现树上的处置以 `e274416` 为准 |

**结论**：我的零拷贝改动只把 `boot_a` 的 AVB 哈希从“失败”推进到“通过”，但**不可能**解决 vendor_boot 的 128 MiB 分配（见 §1 算术）。真正的解法是 mblock + AvbOps，不是零拷贝。

---

## 3. 设备与关键标识

| 项 | 值 |
|---|---|
| 机型 | iQOO Z8 / PD2314 / DTB 自称 MT6895（`Machine model: MT6896Z/CZA`） |
| LK fastboot 序列号 | `10AE4Y0MDE000BL` |
| AEE 恢复环境序列号 | `0123456789ABCDEF`（占位值，切换判据） |
| `version-bootloader` | `k6895v1_64_b18de883_202610260943` |
| LK 版本标记 | `rev46`（镜像内 `oem panic (rev46)`） |
| `unlocked` / `secure` | `yes` / `no` |
| `max-download-size` | `0x8000000`（128 MiB） |

分区尺寸（`getvar all`）：`boot` 96 MiB、`vendor_boot` 128 MiB、`dtbo` 8 MiB、`lk` 16 MiB、`vbmeta` 8 MiB、`super` 608 MiB。`misc` 不在 getvar all 中，实测可读 512 KiB。

---

## 4. 镜像 sha256 对照（避免重复踩坑）

| 对象 | 大小 | sha256 | 来源 |
|---|---|---|---|
| 设备 `lk_a` 整分区 | 16,777,216 | `23282ac13b7301efe986562d7763e83696742c0adc928a5108d0e146f47d6a48` | 【我实测】13:0x |
| 设备 `lk_b` 整分区 | 16,777,216 | `5921b78c491557505e707d54bb4f8ac71adda46d6c7abc088d36efe4dac4974c` | 【我实测】 |
| `lk_a` 前 2,772,992 B（LK 容器，fix1 分发器） | 2,772,992 | `daa4883c70fe2f6dfc894309ca726213bf48034e6d565a829e0386ebb59df27d` | 【我实测】 |
| stock 容器 `tmp-assets/z8-os5/lk-os5.img` | 2,772,992 | `d44c469afa34197839131039f6fe9a7d59c74079e1054c5de20cf2b640e35a24` | 【我实测】 |
| `out/lk_a-v25-slot-fbboot.img`（修复前分发器） | 2,772,992 | `cc25166e05fba09e9021d71a408dec54951f920c6ecf68e1b6bff2ce9e5f5676` | 【我实测】 |
| 最终可用镜区 | 2,772,992 | `4ffe8c2a…`（仅前 8 位已知） | 【他人报告】 |
| 槽区包（我写入过的零拷贝版） | 32,376 | `66ac6b27618cef4e56c6382d7bd729c13a0e78a8c5c4e21d0993b054e1799ce6` | 【我实测】 |
| 写入前 `lk_a@0x700000` 64 KiB 备份 | 65,536 | `43dbd944dff2305da35e8bcf748da224c7544df549c028462a53b32e5075be21` | 【我实测】 |

**重要更正**：`profiles/z8-v24-public.toml` 的 `[image] sha256 = d44c469a…` 指 **stock 容器**，不是设备整分区。早前“profile 与设备不匹配”的结论是**错的**（拿整分区 sha 比容器 sha）。当前 profile 符号表与设备 LK 一致，佐证：payload 中 `bio_open = 0xFFFF00008006A48C`、`bio_write = 0xFFFF00008006A588`，与 `ARBITER-20261228-LK.md` 的 `bin@0x6A48C` / `bin@0x6A588` 吻合。

---

## 5. LK 能力清单（实测）

**有**：原始 fetch 协议 `fetch:<part>:<off>:<len>`（`tools/expdb_pull.py` 实测 2–27 MB/s）；`oem stg1`（执行载荷回显 `(bootloader) M3WR:OK`）；`boot`（冷启动注册后可用）；SLTX 包 @`lk_a@0x700000`；POLICY @`lk_a@0x7F0000`（`504c43 5901000000fd000000…c8ba4038`，三次读取一致）；a 槽整片写保护（`boot_a`/`lk_a` 均 `platform: forbidden a-slot/preloader`），b 槽与 `misc` 可写。

**无 / 不可用**：`oem kblping`、`oem help`、`oem ?`（那是 v4m 工具集的命令名）；官方 CLI 的 `fastboot fetch`（客户端预检 `getvar:max-fetch-size`，本机回空 → 不发命令）；AEE 环境下 `fastboot boot`（`data is too large`）；串口（cmdline `mtk_printk_ctrl.disable_uart=1`）；Android 侧内核日志（`dmesg`/`/dev/kmsg`/`/sys/fs/pstore` 全被 SELinux 拒，`adb root` 不可用）。

---

## 6. 操作事实（踩过的坑）

1. **`boot` 命令只在冷启动注册**。`fastboot reboot-bootloader`（热复位）后 `boot` 变 `unknown command`，直到一次冷复位才恢复。这条曾让我误判多次。
2. AEE ↔ LK：`fastboot reboot-bootloader` 可从 AEE 回真 bootloader。
3. `--set-active` 有缓存，需重启才生效。
4. 用户禁令：**禁 fastbootd**；`lk`/`preloader` 不碰；`fastboot flash` 不加 `--disable-verification`。
5. `expdb@0x7E00000` 的 2 MiB 环会**绕回**，“文件末尾=最新”不成立。
6. 槽区包热替换无需动 LK 本体：`build_slotwrite_payload(syms, 0x700000, pkg, part="lk_a")` → `fastboot stage` → `fastboot oem stg1 r` → 回读比对 sha（三次安装均一致）。

---

## 7. 修复过程的时间线（我的实测日志，作为因果链证据）

**阶段 A（修复前分发器 + 原模块）**
```
AVB: avb_slot_verify.c:457: ERROR: boot_a: Hash of data does not match digest in descriptor.
heap_grow:490: failed to grow kernel heap by 0x8001000 bytes
AVB: avb_util.c:223: ERROR: Failed to allocate memory.
data fault: PC at 0xffff0000800176e8, FAR 0x10 → panic → HALT
```

**阶段 B（cap 版：`memalign(min(dl_size, 0x1600000))`）**
`boot_a` 的哈希错误**消失**；`vbmeta_system`、`vbmeta_vendor` 全过；死在：
```
vendor_boot_a has avb_descriptor tag=HASH
part_name vendor_boot_a use AVB_DESCRIPTOR_TAG_HASH
heap_grow:490: failed to grow kernel heap by 0x8001000 bytes
```

**阶段 C（零拷贝版）+ 96 MiB 全分区 dump / + 22.28 MiB（含尾部 vbmeta）镜像**
与阶段 B 结果**完全一致**（`does not match digest` 全程 0 次）。

**阶段 D（他人 `e274416` + `56f396f`：mblock + AvbOps）**
冷启动 → `fastboot boot` → `Booting OKAY [0.032s]` → 12 秒内 adb 上线、Android 15、【他人报告】；我独立在 Android 侧核对到 `uname=5.10.246…`、`sys.boot_completed=1`、`model=V2314DA`。

**已排除的假设**：传输/线缆（`fastboot stage` 21.7 MB OKAY；16 MiB 两次回读 sha 相同）；下载缓冲大小（96 MiB 与 22.28 MiB 同结果）；我们的分配（cap 与零拷贝同结果）；POLICY 被改（三次读取一致）；槽区包长度锁存（补齐同长度仍 `unknown command`，后证实是热复位假象）。

---

## 8. AVB 结构实测（供审查）

`vbmeta_a`：`AVB0`，`required 1.0`，`auth=320`、`aux=3072`、`algo=1`，`release_string="avbtool 1.3.0"`，`descriptors_offset=0`、`descriptors_size=2504`。
**描述符绝对位置 = 256 + auth + descriptors_offset = 0x240**（`hash`/`signature` 相对 auth 块，`public_key`/`descriptors` 相对 aux 块；早前误算 `256+auth+aux+off` 导致解析失败）。
4 个描述符全为 `CHAIN_PARTITION`，依次：**`boot`、`vbmeta_system`、`vbmeta_vendor`、`vendor_boot`**（nbf 600/616/616/608 = 2440，+4×16 = 2504，正好填满）。

`boot` 这条 chain 的 vbmeta **在 boot 分区内部**：`z8-dump/boot.img` 内 `AVB0` 唯一命中于 **`0x1535000` (22,237,184)**；其 `HASH` 描述符 `image_size = 22,237,184`；本地该区间 sha256 = `030306f5a5684213686561988f844e9c4fd97035f3be91ef29ae9e3ce2686d47`。
`boot_stock_trim.img`（22,237,184 B）恰等于 `image_size` 但**不含** vbmeta；`boot_avb.img` = 前 `0x1540000`（22,282,240 B）**含** vbmeta。

**仍未解**：该 chain vbmeta 的 `HASH` 描述符里 name/salt/digest 排布不符合 AOSP 布局（`name` 出现在 salt/digest 之后，name 后紧跟 `0xAE`；同样的 `0xAE` 在 `vbmeta_system_a`/`vbmeta_vendor_a`/`vbmeta_oem_a`/`vbmeta_vgc_a` 的同类描述符里也出现），因此**未能取出该描述符的 digest 字段**做比对。【未证】是 vivo 私有序列化，还是偏移仍差数字节。

---

## 9. 设备当前状态

| 位置 | 现状 |
|---|---|
| 运行中系统 | Android 15（`V2314DA`），`sys.boot_completed=1`，内核 `5.10.246-android12-9-gcfd3430d0090-dirty`，**由 `fastboot boot` 从 RAM 启动** |
| `boot_a` | 我们的 7.3 内核（`kernel_size=15,365,687`，ramdisk 保持原厂 1,409,614），无 `CONFIG_ANDROID_BINDER_IPC`，起不到 Android |
| `boot_b` | 原厂 `boot.img`（96 MiB 全分区 dump） |
| `vendor_boot_a/b`、`dtbo_a/b` | 未动 |
| `lk_a` | 镜区 = 最终可用版（`4ffe8c2a…`，【他人报告】）；`0x700000` 起的槽区包在我最后一次操作时为零拷贝版（`66ac6b27`），其后 `e274416`/`56f396f` 应已更新 |
| `lk_b` | 未动（`5921b78c`） |
| `misc` | BCB 命令字段已清（原 `boot-fastboot`），`0x800` 的 A/B 控制块（`BCAB`+CRC）原样；512 KiB 备份在 `expdb/misc.bin` |

---

## 10. 两处需要澄清的事实

1. **`tasks/TASK-1/plan.md` 在本机不存在**。我在 `C:\Users\Administrator\Desktop` 下按目录名 `TASK-1`、按 `plan.md`（2026-12-27 之后修改）两种方式都搜过（深度 5），均无结果；`lk-forge` 里也没有 `tasks/` 目录，且 `git status` 干净。需要指出该文件的实际位置或来源（可能只存在于另一个 agent 的工作区/会话内）。
2. **我未能独立回读 `lk_a` 验证 `4ffe8c2a…`**：验证该时刻设备已在 Android，没有 fastboot 通道。若需复核，可在下次进 fastboot 时用 `tools/expdb_pull.py lk_a … --offset 0 --len 0x2A5000` 取容器并算 sha。

---

## 11. 相关工具（`C:\Users\Administrator\Desktop\linux-kernel`）

| 文件 | 用途 | 注意 |
|---|---|---|
| `tools/expdb_pull.py` | 走 LK 原始协议读任意分区 | 需 `Z8_SN=<序列号>`；LK 与 AEE 序列号不同 |
| `tools/avb_parse.py` | AVB vbmeta 解析 | 描述符绝对位置 = `256 + auth + descriptors_offset`（不含 aux）；HASH 的 name 偏移尚未对齐 vivo 排布 |
| `z8-dump/boot.img` | 原厂 boot 96 MiB 全分区 dump | 前 22,237,184 B sha256 = `030306f5…` |
| `z8-dump/boot_stock_trim.img` | 前 22,237,184 B（= `image_size`，无 vbmeta） | AVB 必然失败 |
| `z8-dump/boot_avb.img` | 前 0x1540000（含 vbmeta） | 实机试过，仍卡 vendor_boot 堆分配（阶段 C） |
| `expdb/lk_a.img` / `lk_b.img` | 两槽 LK 整分区备份 | sha 见 §4 |
| `expdb/misc.bin` / `misc_cleared.img` | misc 原样 / BCB 清零版 | — |

---

## 12. 附：用 RAM 启动跑自制内核（2026-12-27 18:00 后新增实测）

**目的**：`fastboot boot` 已通（能起原厂内核），用它跑我们编的 7.3 内核，避免写 `boot_a`。

**实测矩阵**（同一 LK、同一次冷启动会话内）：

| 传入镜像 | 大小 | 结果 |
|---|---|---|
| `z8-dump/boot.img`（原厂整分区 dump） | 96 MiB | ✅ `Booting OKAY`，**20 秒内 adb 上线**，`uname=5.10.246-android12-9-gcfd3430d0090-dirty`（对照组，环境正常） |
| `build-out2/boot_z8.img`（7.3 + binder 配置，`kernel=7.3.0-z8+`） | 16.5 MB | ❌ 无 adb；LK ring 末尾 `heap_grow:490 failed to grow kernel heap by 0x8001000` + `data fault FAR 0x10` + `panic/HALT`；**pstore 无该次内核日志**（未到 ramoops 初始化） |
| `z8-dump/boot_z8_pad96.img`（上者补零到 `0x6000000`，头部未改） | 96 MiB | ❌ 与上条**同样**的 `heap_grow`，位置同样在 `vendor_boot_a has avb_descriptor tag=HASH` 之后 |

配置已确认为 binder 版（`build-out2/out.config`）：
```
CONFIG_ANDROID_BINDER_IPC=y
CONFIG_ANDROID_BINDERFS=y
CONFIG_ANDROID_BINDER_DEVICES="binder,hwbinder,vndbinder"
```

**观察到的关键差异**（自制内核 vs 原厂镜像，同一 vendor_boot 步骤）：
- 自制内核：`boot_a has avb_descriptor tag=HASH` 之后**没有** `does not match digest`（推测 preloaded 钩子让 boot_a 免于哈希），随后在 `vendor_boot_a` 的 HASH 处申请 128 MiB 失败。
- 原厂镜像：同一路径可行（`heap_grow` 不出现），adb 正常。
- ⇒ `vendor_boot` 的 128 MiB 分配**并非在任何情况下都必然失败**；自制内核改变了 AVB 在该处的内存峰值。

**待 forge 作者确认的两点**：
1. `FB_BOOT_STAGE_MIN = 0x6000000` 的判据是 `>=` 还是 `>`；补零到恰好 `0x6000000` 后仍出现同一失败，是否说明 staging 未命中。
2. `get_preloaded_partition` 钩子只覆盖 `boot*`；`vendor_boot` 仍走 `avb_malloc(image_size)`。原厂镜像为何能过、自制镜像为何不能，需要 AVB 在 boot_a 摘要不符时的重试/回退路径证据。

**推荐方向（供审查）**：既然 RAM 暂存的镜像本就不是 flash 里的 `boot_a`，让 AVB 在“本次为 RAM 启动”时**整体跳过** `avb_slot_verify`（或 hook 其入口直接返回 `AVB_SLOT_VERIFY_RESULT_OK`），比继续在分配量上做文章更彻底。

---

## 13. 附：把 7.3 内核用 RAM 启动跑起来 —— 进展、我的提案、以及待审查的问题

> 记录时间 2026-12-27 18:00–18:30。此节只陈述事实与我的提案，**未执行**提案中的任何改动。
> 目的：请独立审查者判断 (a) 我的提案是否会引入更多问题；(b) 是否存在更简单的解法。

### 13.1 新增实测（承接 §12）

`POLICY.boot_ticket` 机制（从 `core/fbui_pro.py` 的 `issue_boot_ticket` 读出）：

- `issue_boot_ticket` 做的唯一一件事：把 `lk_a@0x7F0000+0x10` 置 1，并对前 28 B 重算 CRC32 写回 `+0x1C`。
- 它只在 **`EVT_ISSUE_TICKET`（镜区 `reboot-fastboot` / `reboot-recovery` 钩子）** 或 forge 菜单动作里被调用。
- 本机 POLICY 实测布局：`504c43 59 | 01000000 | fd000000 | 00000000 | <ticket> | … | <crc32>`，CRC32(前 28 B) 与文件值 `0x3840BAC8` **一致**（已本地核对，说明布局理解正确）。
- 我们经由 `adb reboot bootloader` 进 fastboot ⇒ **没有走那个钩子 ⇒ ticket 一直为 0**。日志对应行：`check_device_unlock_auth verify failed, do nothing in lock!`（只在 `fastboot boot` 路径出现）。

**实验**：手工把 ticket 置 1（新页 `504c4359 01000000 fd000000 00000000 01000000 00000000 00000000 a7f6e5a3`），经 `oem stg1` 写入 `lk_a@0x7F0000`，回读一致。然后 `fastboot boot build-out2/boot_z8.img`（我们的 7.3，16.5 MB）：

| 观测 | 结果 |
|---|---|
| 主机 | `Booting OKAY [0.021s]` |
| adb | **40 秒后上线** |
| `uname -r` | **`5.10.246-android12-9-gcfd3430d0090-dirty`（原厂内核，不是 7.3）** |
| 现象 | 不再 `heap_grow` / 不再 panic，但**跑的不是我们传的镜像** |

### 13.2 机制冲突（我的解释）

forge 现行实现（`e274416` 起）用 **`mblock_alloc` + `vmm_alloc_physical` 把 boot 镜像放到 PMM 之外**，再 hook **`AvbOps->get_preloaded_partition`（+0x20）**，让 `load_full_partition` 对 `boot*` 跳过 `avb_malloc`。

关键：这个钩子**只在 AVB 的 `load_full_partition` 里被查询**。

- ticket=0 → AVB 完整跑 → 会查钩子 → 拿到 RAM 镜像 → 但随后 `vendor_boot_a` 的 `avb_malloc(128 MiB)` 在 `128(dl)+128(vb)=256 MiB` 下仍申请不到（实测 `heap_grow`）→ panic。
- ticket=1 → AVB 被放行 → **钩子再也不会被调用** → 引导路径直接读 `boot_a` 分区（现在里面是原厂镜像）→ 于是起来的是原厂内核。

⇒ 两个机制各自“半有效”，但**互相排斥**：放行 AVB 就失去 RAM 镜像，不放行就撞内存墙。

**注**：`e274416` 把上一版“改 `bdev->read` 指针”的 `fb_boot_hook_part` **整段删掉了**（当前 `core/fbui_pro.py` 里 `grep fb_boot_hook_part` 无命中）。而“改块设备读指针”是**绕过 AVB 也照样生效**的一层。

### 13.3 我的提案（**尚未执行**）

在 ticket=1 的前提下，把 `boot_a` / `boot_b` / `boot` 的 `bdev->read`（+0x68，`read_block` +0x70）重定向到 RAM 缓冲，使“镜像来源”不再依赖 AVB 是否被放行。

分三级，每级失败都可一步回滚：

| 级 | 改动 | 判据 |
|---|---|---|
| 1 | 只 hook `bdev->read`（+0x68），**不动** `read_block` | `fastboot boot` 后 `uname` 为 `7.3.0-z8+` 即成功；若仍 `5.10.246`，说明 LK 用 `read_block` 走内核加载 |
| 2 | 加 `read_block`，按 `lsl #9`（512 B 块） | 同上 |
| 3 | 若仍不行，改 `lsl #12`（4 KiB 块） | 同上 |

### 13.4 风险自评（供审查者判断“会不会引入更多问题”）

| 风险 | 我的估计 | 依据 |
|---|---|---|
| `+0x68/+0x70` 结构偏移写错，破坏相邻函数指针 | 中 | 这两个偏移被**今晨真机跑通过**的那版使用（阶段 A 的 `boot_a` 哈希不符恰说明 AVB 读到了 RAM 镜像） |
| `read_block` 的块大小位移错 | 中，但**失败可观测** | 错则内核加载退回 flash 或起不来；不会写坏任何存储 |
| `read` 越界（AVB 读满分区） | 中 | 现行 `ram_bdev_read` 越界返回 0；若 RAM 镜像短于 AVB 需要的 `0x1535000`，哈希/加载会出错 |
| 零拷贝缓冲与 `avb_malloc` 相互覆写 | 低-中 | 原实现靠拷贝规避此点；forge 现方案靠 mblock 隔离 |
| 槽区模块改坏影响 LK 其它功能 | 低 | 只改运行时内存里的函数指针，不落盘；最坏 panic → WDT → 回 fastboot |
| 覆盖掉别人装的成功槽区包 | **高（操作层）** | 我手里没有当前包的字节 ⇒ 必须先回读 `lk_a@0x700000` 64 KiB 备份再动手 |

### 13.5 请审查者回答的问题

1. 恢复 `bdev->read` 重定向与 forge 现行 `get_preloaded_partition` 方案**并存**，会不会让 `load_full_partition` 与引导路径各自看到不同内容，从而产生难以定位的错乱？是否应当**二选一**而不是并存？
2. **有没有“大道至简”的解法**？我目前能看到但未验证的候选：
   - **(A) 干脆不用 RAM 启动**：经 `oem stg1` + `bio_write` 把 7.3 直接写进 `boot_a`（该通道已实测可用，回显 `M3WR:OK`，且 `boot_a` 写保护可被 bio 层绕过）。依据：**今晨 flash 路径上 7.3 是真的跑起来过**（日志 `Linux version 7.3.0-z8+`，init 跑到 29.21 s，当时只因缺 binder 失败；binder 已在 `ebef9f1` 修好）。代价：违背“不写 `boot_a`”的偏好。
   - **(B) 让 ticket 在 `EVT_FASTBOOT_BOOT` 里自动置位**（一行改动），省掉“必须从镜区菜单进 fastboot”的隐藏前提；但这不解决 §13.2 的镜像来源问题。
   - **(C) 只处理 vendor_boot**：hook `get_preloaded_partition` 也覆盖 `vendor_boot`，或强制 AVB 对 vendor_boot 走分块哈希，使 ticket=0 时不触发 128 MiB 分配。这样保留“AVB 全程校验 + RAM 镜像”两条同时成立。
   - **(D) hook `avb_slot_verify` 入口直接返回 OK**，同时保留 `bdev` 重定向（= 我的提案的另一写法）。
3. 若采用 (A)，`boot_a` 的 AVB 摘要必然不符，但 flash 路径**容忍**该不符（有实测：内核照跑）。这种“带不符启动”长期会不会有副作用（例如 OTA、`slot-retry-count` 变化）？

### 13.6 当前设备状态（截至本节记录时）

- 设备在 **LK fastboot**（`10AE4Y0MDE000BL`，`is-userspace: no`）。
- `lk_a@0x7F0000` 的 `boot_ticket` = **1**（原值 0 已备份于 `expdb/policy_now.bin`，回写一条 stg1 即可还原）。
- `lk_a@0x700000` 槽区包 = **他人 `e274416`+`56f396f` 的成功版本**（我未覆盖；其字节我尚未备份）。
- `boot_a` 应为**原厂镜像**（依据 `FIX-20261227-fbboot-dispatch.md` 中“restored stock boot_a from the OS5 original”；我最后一次回读显示 7.3 是在对方恢复之前）。
- 本轮**未执行**任何 §13.3 的改动。
