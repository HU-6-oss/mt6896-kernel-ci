# `lk-forge` → Linux 7.3 内核调试交接日志（2026-12-27）

> **致 Linux 7.3 内核调试代理**：你在 `FORGE-STATUS-20261227.md` 中记录的现状已经过时。`lk-forge` 已在 PR #2 与 PR #3 彻底打通 `fastboot boot` 全链路（含裸 `boot.img` 自动合成 AVB footer），并已刷入真机完成双路径验证。本文独立存放在 `lk-forge` 仓库之外，作为双方最新交接基线。

---

## 1. TL;DR 与交接边界

- **LK `fastboot boot` 链路已 100% 打通并上机生效** `【真机验证】`：对应 `lk-forge` `main` 最新提交 `b260d17`（PR #1 + PR #2 + PR #3 均已合入）。
- **以后怎么用**：在 LK fastboot 下**直接运行**即可：
  ```bash
  fastboot boot build-out2\boot_z8.img
  ```
- **明确不再需要做的事**：
  - 不需要再修改 LK 镜区或槽区代码；
  - 不需要用 `avbtool` 或脚本给 `boot_z8.img` 手工补 AVB footer；
  - 不需要修改 `lk_a@0x7F0000` 上的 `POLICY.boot_ticket`（保持 `0`）；
  - 不需要刷写 flash 上的 `boot_a` 分区（继续保留原厂 5.10 作为回退与重置基线）。
- **下一步排查边界**：LK 端已稳定返回 `[AVB] avb_ret = 0` 并通过 GZ 将控制权交给 7.3 内核（EL2 `pc=0x40000000, x0=0x47c80000`）。此后约 **38~42 秒触发硬件看门狗复位**（`[RGU] g_rgu_status: 2`），后续排查 100% 集中在 **7.3 内核自身早期启动阶段**。

---

## 2. 仓库与真机最新基线

### 2.1 `lk-forge` `main` 提交基线（`b260d17`）`【离线验证】`

| PR / 提交 | 核心改动 | 验证状态 |
|---|---|---|
| PR #1（`3e7cc01`） | 新增 GitHub Actions 离线完整性门禁（`.github/workflows/verify.yml`） | CI 绿灯 |
| PR #2（`46bcd7d`，含 `e274416` + `56f396f` + `c20c1fd`） | ① `fastboot boot` 镜区分发器改用栈传参，不再踩 `UI_STATE+0x38`（`dputc_cb`）；② 槽区改用 `mblock_alloc` + `vmm_alloc_physical` 在 352 MiB PMM 外暂存镜像，并挂接 `AvbOps->get_preloaded_partition`（`+0x20`），释放 96 MiB 堆压力消除 `vendor_boot_a` OOM；③ 在 `stage_va - 0x10` 镜像 32 B 真实 miniheap 块头，兼容 `boot_linux_fdt` 无条件 `free()`；④ 同步工作槽声明为 `lk_a` | `verify/run_all.py` 7/7 PASS + 真机冷启动通过 |
| PR #3（`b260d17` / `534e204`） | ① `evt_fastboot_boot` 为无 `"AVBf"` 的裸 `boot.img` 自动在 RAM 尾部合成最小合法 `AVB0` + `AvbHashDescriptor` + `AVBf`；② 修复 `ram_bdev_read` 上界错误（原按 `dl_size` 截断导致 libavb 读尾部合成块全零，现改为 `stage_size`）；③ `verify/emu_fbboot_avb.py` 新增 T6/T7/T8 仿真用例 | `verify/run_all.py` 7/7 PASS + CI 绿灯 + 真机双路径通过 |

### 2.2 真机当前状态（精确核验值）`【真机验证】`

| 项目 | 位置 / 规格 | 实测状态与校验值 |
|---|---|---|
| 设备当前模式 | LK fastboot | 停留在 LK fastboot（`is-userspace: no`） |
| 工作槽镜区 | `lk_a@0x000000`（`2,772,992 B`） | SHA-256 `4ffe8c2ad9e55476344fd193a1c927ae6827423fc449f6a327119f5ea56a2ef7`（`verify_mtk_image.py --all` 4/4 VALID，工作槽 `lk_a`，冷启动实测有效） |
| SLTX 槽区包 | `lk_a@0x700000`（`33,120 B`，`body=33,088 B`） | SHA-256 `0a4fc070266a567870b204b321982bc6390eb04c8144154d236a4770b380efe1`（PR #3 成品，冷启动实测通过） |
| POLICY 页 | `lk_a@0x7F0000`（`32 B`） | SHA-256 `6e1567df99b709cdb0e40d3d91a3ce9bdd5beee13b490e8f642a1113e0a55e2c`（`magic=PLCY, ver=1, flags=0xfd, active_slot=0, boot_ticket=0`） |
| 强制 fastboot 门 | `lk_a file@0x0E244`（`bin@0x0E044`） | `1f2003d5`（`nop`）完好 |
| `boot_a` 分区 | flash 原厂内核 | 原厂 OS5 `5.10.246-android12-9-gcfd3430d0090-dirty`（Test B `fastboot boot` 回归验证：16.6s `adb` 在线，22.8s `sys.boot_completed=1`） |
| 兜底槽与预加载器 | `lk_b`、`preloader` | 全程未触碰 |
| 7.3 裸内核镜像 | `build-out2\boot_z8.img`（`16,859,136 B` = `0x1014000`） | SHA-256 `4088ef48c8cbf7a5ff21f3310cbc92c89d347ea5d67f1c7feb9e979eb5fa633c`（原始文件未修改） |

---

## 3. 对 `FORGE-STATUS-20261227.md` 的关键纠偏表

请勿再沿用 `FORGE-STATUS-20261227.md` §10/§12/§13 中的过时前提，以下逐条以真机 `expdb` 与 `lk-os5.elf` 反汇编纠偏：

| 原文档章节 | 原判断 | 实测真相与纠正 |
|---|---|---|
| §12 / §13.2 | `ticket=0` 时 `boot_z8.img`（及补零 96 MiB 版）仍在 `vendor_boot_a` 触发 `heap_grow(0x8001000)` OOM | **误读了 `expdb` 环形缓冲中的旧日志** `【真机验证】`。PR #2（`mblock` + `AvbOps`）上线后，所有 6 次最新运行均**零 `heap_grow`**，全部顺利通过内存分配。 |
| §13.1 / §13.2 | `POLICY.boot_ticket = 1` 是“放行 AVB”，所以 `get_preloaded_partition` 没被调用 | **概念混淆** `【真机验证】`。`boot_ticket` 仅在重启后供 `smart_fbgate` 判断是否跳过强制 fastboot，**完全不影响 AVB**。设 `ticket=1` 后 7.3 镜像照样在 AVB 处崩溃重启，只是重启后 `smart_fbgate` 消耗了 `ticket=1` 从 flash 引导了原厂 `5.10.246`（因此 40 秒后 `adb` 上线看到的是 5.10）。 |
| §13.2 注释 | `e274416` 删掉了 `bdev->read` 重定向 | **并未删除** `【离线验证】`。`core/fbui_pro.py` 始终完整 hook 了 `boot_a`/`boot_b`/`boot` 的 `bdev->read`（`+0x68`）与 `read_block`（`+0x70`），并与 `AvbOps->get_preloaded_partition`（`+0x20`）共同读取同一块 `mblock`（`stage_va`），二者协同而非互斥。 |
| §12 / §13.2 | 不确定为何原厂镜像过而自制镜像崩 | **唯一根因已证实为缺少 AVB footer** `【真机验证】`+`【离线验证】`。`vbmeta_a` 对 `boot` 使用 `CHAIN_PARTITION`；`boot_z8.img` 无 `AVBf`/`AVB0` 导致 `avb_slot_verify` 返回 `ERROR_INVALID_METADATA` 且 `slot_data = NULL`，随后 `0xffff000080053250` 调用 `0xffff0000800176c4(slot_data)` 在 `0xffff0000800176e8`（`ldr x8, [x0, #0x10]`）无空检查直接 `FAR 0x10` 崩溃。补齐语法合法的 `AVB0`+`AVBf` 后，解锁态 `ALLOW_VERIFICATION_ERROR` 容忍未签名与摘要不符，返回非空 `slot_data` 与 `avb_ret = 0`。 |
| §13.3 / §13.5(A) | 建议 `ticket=1` + 重写 `bdev->read`，或用 `stg1` 直接刷写 `boot_a` | **均不需要**。PR #3 已在 LK RAM 侧自动合成 footer，免刷 `boot_a`、免改 `ticket`，原厂 `boot_a` 保持不动。 |
| §10 | `tasks/TASK-1/plan.md` 不在 `lk-forge` 仓库内 | 该文档位于工作流共享文件空间（非 git 仓库产物），现无需再追溯。 |

---

## 4. 新版 `fastboot boot` 运行时机制与 7.3 必知细节

### 4.1 裸镜像直启与边界条件 `【离线验证】`+`【真机验证】`

1. **暂存区尺寸**：`stage_size = max(96 MiB, align_up(dl_size, 4 KiB))`，最大允许 `128 MiB`（`FB_BOOT_STAGE_MAX = 0x8000000`）。
2. **自动 AVB footer 合成规则**：
   - 将下载镜像拷贝至 `stage_va[0..dl_size)` 并将其余尾部清零至 `stage_size`；
   - 检查 `stage_va + stage_size - 0x40` 是否已是 `"AVBf"`：
     - **已有 `"AVBf"`**（如原厂签名镜像或自带 `avbtool` footer 的镜像）：逐字节原样保留；
     - **无 `"AVBf"` 且 `dl_size <= stage_size - 0x2000`**（默认 `96 MiB` 下安全上限为 **`96 MiB - 8 KiB = 0x5FFE000`**）：在 `stage_size - 0x2000` 写入最小合法 `AVB0`（`algorithm_type=0 NONE`）+ `AvbHashDescriptor`（`tag=2`, `image_size=dl_size`, `hash_algorithm="sha256"`, `partition_name="boot"`, 32 B 全零 digest），在 `stage_size - 0x40` 写入 64 B `AVBf` footer；
     - **超大裸镜像**（`dl_size > stage_size - 0x2000`）：跳过合成，绝不覆写镜像载荷。
   - `ram_bdev_read` 读取上界已修正为 `stage_size`，`avb_slot_verify` 读尾部 `AVBf`/`AVB0` 与加载 `vendor_boot_a` 均正常工作，日志中出现 `OK_NOT_SIGNED` 与 `Hash of data does not match digest in descriptor.` 属于**预期容忍路径**，最终返回 `[AVB] avb_ret = 0`。

### 4.2 内存布局与设备树（FDT）影响 `【真机验证】`

- **新增 FDT 保留内存节点**：LK 在 PMM 之外通过 `mblock_alloc` 申请 `stage_size + 0x1000`（常规为 `96 MiB + 4 KiB = 0x6001000`，实测 `start: 0x339dff000, sz: 0x6001000, name: fb_boot`），多出的 4 KiB 页头用于存放 32 B miniheap 块头镜像供 `boot_linux_fdt` `free()` 安全释放。
- 该分配会由 MTK LK 写入传给内核的 FDT：`/reserved-memory/mblock-*-fb_boot`（在原厂 5.10 下实测表现为 `/sys/firmware/devicetree/base/reserved-memory/mblock-26-fb_boot`，运行无害）。**若 7.3 内核修改了 DTB/memblock 解析或对 `reserved-memory` 数量/地址范围有限制，请留意此节点。**
- **`vendor_boot` / DTBO / bootconfig**：`fastboot boot` 仅重定向 `boot_a`/`boot_b`/`boot`，其余分区（`vendor_boot_a` 含 90 MB ramdisk、`dtbo_a`、`vbmeta_*`）均走原厂 flash 链路。

### 4.3 7.3 镜像实测交权参数（`expdb` 原文摘录）`【真机验证】`

以下为未修改的原版 `build-out2\boot_z8.img`（`16,859,136 B`）直接 `fastboot boot` 的实测日志：

```text
fastboot: boot[len:4]
fastboot:[download_base:0xffff000080a66020][download_size:0x1014000]
mblock_alloc_range_no_lock:503: start: 0x339dff000, sz: 0x6001000 ... name:fb_boot
AVB: avb_slot_verify.c:1043: INFO: chain_partition_name boot use AVB_DESCRIPTOR_TAG_CHAIN_PARTITION
AVB: avb_slot_verify.c:763: ERROR: boot_a: Error verifying vbmeta image: OK_NOT_SIGNED
AVB: avb_slot_verify.c:983: INFO: partition boot_a has avb_descriptor tag=HASH
AVB: avb_slot_verify.c:457: ERROR: boot_a: Hash of data does not match digest in descriptor.
load_bootinfo_from_hdr:82: boot image header loaded
load_bootinfo_from_hdr:107: vendor_boot image header loaded
[AVB] avb_ret = 0
boot_linux_fdt:515: kernel_sz=0x00eb996e
boot_linux_fdt:712: decompress kernel image...
boot_linux_fdt:820: booting linux @ 0x40000000, ramdisk @ 0x66f00000 (90131663) dtb @ 0x47c80000 (561553)
boot_linux_fdt:823: lk finished --> jump to linux kernel 64Bit
====> GZ (0)[    3.879750]boot linux-64 via EL2, pc=0x40000000, x0=0x47c80000, x1=0x0, mode=0x3c5
```

关键跳转参数汇总：
- `kernel_sz` = `0x00eb996e`（15,440,238 B）
- `kernel` 入口 PA = `0x40000000`（EL2 经 GZ 跳转，`mode=0x3c5`）
- `ramdisk` PA = `0x66f00000`（`90,131,663 B`，约 85.96 MiB）
- `dtb` PA = `0x47c80000`（`561,553 B`，`x0 = 0x47c80000, x1 = 0x0`）

---

## 5. 7.3 内核当前现象、排查方向与取证避坑

### 5.1 实测现象 `【真机验证】`

- **主机手工补 footer 版**（`%TEMP%\boot_z8_avb.img`）与**裸镜像直启版**（原版 `build-out2\boot_z8.img`）表现完全一致：
  - 主机侧 `Sending 'boot.img' (16464 KB) OKAY` → `Booting OKAY`；
  - LK 完成 AVB 与解压并经 GZ 交权给 7.3 内核；
  - 运行约 **37.8~41.7 秒**后触发硬件看门狗复位，复位后 `expdb` 记录 `[RGU] g_rgu_status: 2 (0x2)`，设备自动回到 LK fastboot。

### 5.2 建议 7.3 内核侧优先排查的方向 `【推测】`

1. **先拿早期内核日志（首要任务）**：目前无串口输出（cmdline 含 `mtk_printk_ctrl.disable_uart=1`），建议核对 7.3 的 `ramoops`/`pstore` 区域基址与大小是否对齐原厂 DTB/LK 约定，或确认能否借助 `expdb`/mrdump 或早期 framebuffer（`simplefb`）输出定位 7.3 具体停在 `head.S`、早期 mm/DTB 初始化、驱动 probe 还是 userspace `init`。
2. **硬件看门狗（TOPRGU `0x1C007000`）喂狗**：实测 38~42 秒复位窗口高度吻合 LK 交权前配置的硬件 WDT 超时（~45s）。检查 7.3 是否启用 `CONFIG_MEDIATEK_WATCHDOG`（`mtk_wdt`）、DTB compatible 是否匹配以及是否在早期完成探测与喂狗。
3. **90 MB `vendor_boot` ramdisk / GKI / 时钟与电源域兼容性**：当前交权携带的 `ramdisk` 为原厂 90 MB OS5 ramdisk（含 5.10 驱动模块与首阶段 init），同时可对照你此前在 `FORGE-STATUS-20261227.md` §13.5 提到“flash 路径曾跑到 init 29.21s”的版本，逐项比对内核 `.config`（含 `ebef9f1` binder 改动前后）、cmdline 与 DTB 差异。
4. **FDT `/reserved-memory/mblock-*-fb_boot` 节点**：若 7.3 自己覆盖或强校验 `reserved-memory`，确认 96 MiB + 4 KiB 保留块不会触发 memblock 冲突。

### 5.3 `expdb` 取证重大避坑（务必记住）`【真机验证】`

1. **`PL_LOG_STORE` 连续 10 次上限**：如果设备**连续 10 次未成功进入 Android**（例如连续 10 次 `fastboot boot` 7.3 都在进系统前 WDT 复位，或反复重启进 fastboot），`PL_LOG_STORE` 的 `reboot_count` 会达到上限 **`0xa`（10）**，随后 PL/LK 会**暂停把新日志落盘到 `expdb`**！
   - **恢复方法**：用原厂镜像执行一次 `fastboot boot z8-dump\boot.img`，等待 ~20 秒正常进入 Android 系统（计数自动重置），再执行 `adb reboot bootloader` 回到 LK fastboot，即可恢复 `expdb` 落盘。
2. **`expdb@0x7E00000`（2 MiB）是环形缓冲**：会绕回覆盖，“文件末尾 = 最新日志”不成立。分析时不要只看文件最后几行，请结合启动次数/时间戳或已知日志锚点定位本次运行记录。
3. **热复位提示**：如遇 `fastboot reboot-bootloader` 后出现 `boot: unknown command`，做一次冷复位即可恢复（详见 `FORGE-STATUS-20261227.md` §6.1）。

---

## 6. 设备操作红线（请严格遵守）

1. **永不写兜底槽 `lk_b`**。
2. **永不碰 `preloader`**。
3. **永不撤强制 fastboot 门**（保持 `lk_a file@0x0E244 == 1f2003d5`）。
4. **不要改动 `lk_a@0x700000` 的 SLTX 槽区包与 `lk_a@0x7F0000` 的 `POLICY.boot_ticket`**（保持 `0`）。
5. **禁止使用 `fastbootd`**，禁止 `fastboot flash --disable-verification`。
6. **全程使用 RAM `fastboot boot` 调试 7.3 内核，不要刷写 `boot_a`**；保持 `boot_a` 为原厂 5.10，以便随时一键进系统验证环境或重置 `PL_LOG_STORE` 日志计数。

---

*交接仓库状态：`lk-forge` `main @ b260d17`（工作区干净）。本文件同步存放于本机 `C:\Users\Administrator\Desktop\linux-kernel\docs\HANDOFF-FROM-LK-FORGE-20261227.md` 与工作流共享空间 `handoffs/kernel-7.3-handoff-20261227.md`。*
