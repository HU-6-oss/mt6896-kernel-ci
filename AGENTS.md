# AGENTS.md — 项目工作规范（agent 必读）

## 1. 项目边界

- 设备：iQOO Z8 / PD2314 / MT6896（DTB 自称 MT6895）。LK fastboot 序列号 `10AE4Y0MDE000BL`；AEE 环境为 `0123456789ABCDEF`。
- **内核侧**仓库：`MengWanYu/mt6896-kernel-ci`（当前工作目录 `mt6896-kernel-ci/`）。
- **LK 侧**：`lk-forge`（他人维护）。本仓库内只读它的产物与文档，不改它。

### 铁律（违反即视为工作失败）

1. 只做**内核侧**；不修改 LK 镜区、SLTX 槽包、`POLICY.boot_ticket`。
2. 上机验证**只用 `fastboot boot`**（RAM 启动）；**不写 `boot_a`**。
3. **不碰 `lk_b` / `preloader`**；**禁用 fastbootd**；`fastboot flash` **永不加** `--disable-verification`。
4. 每次改配置/代码，只动**一个变量**；失败先取证再动下一个。

## 2. 记录与可追溯规范（强制）

> 目标：任何人只看仓库就能重现"为什么改、改了什么、验证结果、哪些结论被推翻"。

1. **本地 `docs/` 只允许 `INDEX.md` 一个指针文件**，禁止新增长文档（历史上已产生过大量垃圾 md）。
2. **变更台账 = 仓库 `docs/FIXLOG.md`**，与代码同仓、随提交版本化；`git log` / `git blame` 可追。
3. **每轮迭代 = GitHub Issue 一条评论**（台账帖：`MengWanYu/mt6896-kernel-ci#1`），固定格式：

   ```
   ### 轮次 N — 一句话结论
   - 改动：<commit sha> <文件>
   - 证据：<原始日志要点 / expdb 锚点>（原始转储文件 sha256 前16位）
   - 验证：<命令 + 结果>
   - 结论：成立 / 无效 / 已推翻（附推翻它的证据）
   ```
4. **结论被推翻不许删除**：在 FIXLOG 的"已推翻"表加一行，保留原文 + 推翻它的证据。
5. **commit body 四段**：`证据 / 改动 / 验证 / 结论`。subject 用 `fix(config): …` 这类前缀。
6. 证据必须**可复算**：给出命令、产物 sha256、日志锚点；不接受"我看到了"。

## 3. 取证规范（每条都是踩过的坑）

| 坑 | 正确做法 |
|---|---|
| `expdb@0x7E00000` 是 2 MiB **环形**缓冲，会绕回 | 按**锚点**定位本次记录（`XAGR` 头、已知行），**不要**以"文件末尾=最新"判断 |
| `pstore` 要等 `device_initcall` 才注册 | 早期阶段用 XAGR 环（见下），不要指望 pstore |
| 原生 Windows 下 `gh run download` 会卡死 | 用 `tools/par_fetch.py`（分块并行，实测 533 KB/s vs 单流 20–34 KB/s） |
| `fastboot reboot-bootloader` 是热复位 | `boot` 命令**只在冷启动注册**；`unknown command` 时做一次冷复位（`fastboot reboot`） |
| 裸 `boot.img` 无 AVB footer 会被 LK NULL 解引用 | LK 侧已自动合成；若手工构造镜像需自带 `AVB0`+`AVBf` |
| `PL_LOG_STORE` 连续 10 次未进系统会暂停写 expdb | 每 10 次失败以内，用原厂镜像 `fastboot boot` 进一次系统重置计数 |

### 首选日志通道：XAGR 环

`CONFIG_XAGA_MARKER_WRITER=y`（xaga 树自带）会把每条 `printk` 镜像进 log_store 保留 DRAM
`0x7ffbf000` 的环形缓冲，**扛得住 AP 看门狗/panic 复位**，下次开机由 LK 的 `PL_LOG_STORE`
恢复进 expdb。头部：`u32 magic="XAGR"` / `cursor` / `total`，正文环 `@+0x2000`，长度 `0xE000`。

## 4. 工具（`tools/`）

| 工具 | 用途 | 关键参数 |
|---|---|---|
| `expdb_pull.py` | 走 LK 原始协议读任意分区（2–28 MB/s） | 需 `Z8_SN=<序列号>`；`--offset/--len` |
| `xagr_parse.py` | 解 XAGR 环（全分区搜魔数，不假设落点） | `python tools/xagr_parse.py <dump.bin>` |
| `par_fetch.py` | 并行下载 Release 资产 + sha256 校验 | `<tag> <文件名> <输出目录>`，默认 32 路 |
| `avb_parse.py` | 解析 vbmeta 描述符 | 描述符绝对位置 = `256+auth+descriptors_offset` |
| `z8-test.sh` | 设备状态/日志/刷写辅助 | `status` / `logs` |

## 5. 标准流程

```
改一个变量（configs/z8_minimal.config）
  → commit（body 四段）
  → CI z8-fast 产出 boot_z8.img 到 Release z8-boot（按 HEAD.txt 的 run id 认版本）
  → python tools/par_fetch.py z8-boot boot_z8.img build-outN
  → adb reboot bootloader（冷启动，确保 boot 命令已注册）
  → fastboot boot build-outN/boot_z8.img
  → 等复位 → python tools/expdb_pull.py expdb expdb/full.bin --len 0x8000000 --quiet
  → python tools/xagr_parse.py expdb/full.bin
  → Issue #1 追加一条评论 + 必要时更新 docs/FIXLOG.md
```
