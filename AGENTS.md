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
7. **证据锚点三元组（强制）**：凡引用内核日志的结论，必须写成
   `(dump sha256 前16位, XAGR 偏移, total)`，例如 `(17f41d8b…, 0x7E76000, 77930)`。
   理由：`#N` 会因缓存复用而重复，expdb 里长期保留 7 份以上历史副本；
   没有三元组就无法判定"我看的到底是哪一份"，此前已因此误判过两次。
8. **判不了就标 SKIP，不许猜**：环形区回绕（`total > 0xE000`）后早期日志必然丢失，
   `tools/xagr_verdict.py` 会把对应判据标 `SKIP`。**SKIP ≠ FAIL**，报告里必须原样引用，
   不许把"日志被覆盖"写成"功能回退"。

### 2.1 构建加速与守卫（强制）

1. `out/` 缓存保持**精确 key**（tree + configs + patches 哈希），**禁止加宽泛 `restore-keys`**：
   压平 mtime 之后，撤回/修改补丁会让源文件回到 pristine 而 `.o` 仍是旧的，make 不重编 ——
   静默产出错误内核（`#17` 实测）。代价不是构建失败，比失败更糟。
2. 构建加速只走 **ccache**（按预处理内容哈希，与 mtime 无关）。
3. 两道守卫，缺一不可：
   - **产物哈希必须变**：`boot_z8.img` 的 sha256 与上一版相同、而 `configs/**` 或 `patches/**`
     有变更 ⇒ 判为"改动未生效"，**不发车**；
   - **补丁文件集确定性复编**：取 `patches/*.patch` 里所有 `+++ b/` 路径对应的 `.o`，
     `CCACHE_DISABLE=1` 重编后比对 sha256，不一致即失败。
     **必须是确定性采样，不能是随机采样**——随机抽 50/18000 命中那个陈旧对象的概率只有 0.3%，
     防不住 `#17`。
4. ccache 变快之后"耗时"不再是有效信号；判断改动是否落地只看 `out.config` 与产物 sha256。

### 2.2 操作纪律（两条都是实际踩过的）

1. **多文件提交前先 `mkdir -p` 目标目录**，并把每个 `cp` 的返回码单独回显。
   一次 `&&` 链在中间断掉时，后面的 `cat > msg` 不会执行，但下一行的推送命令照样运行 ——
   结果就是**空 commit message** 的提交（`04b24634` 就是这么来的）。
2. **不要把 `cat`/heredoc 放进 `&&` 链的尾部**；消息先落文件，再单独调用推送，并检查文件非空。
3. **禁止用 shell heredoc 生成含反斜杠/heredoc 的文本**（脚本、YAML、补丁）：
   JSON→shell→python 三层转义会把 `
` 变成真换行，已因此报废过三轮
   （补丁 `0006` 编译失败、workflow 被写坏两次）。一律先用文件写入工具落盘，再按行拼接。

### 2.3 每轮开独立 Issue（不要只往 #1 追加评论）

GitHub 的 **label 只能贴在 Issue 上，贴不到评论上**。所以想按 `verdict:*` / `area:*` 筛历史轮次，
就必须每轮一个 Issue：

1. 用 `.github/ISSUE_TEMPLATE/round.yml`（轮次记录表单）开新 Issue —— 缺证据锚点提交不了；
2. 在 `#1`（台账帖）里只加一行：`轮次 N — 一句话 — #<新 issue>`；
3. `docs/FIXLOG.md` 的索引表加同一行，链接指向该 Issue。

历史 1~24 轮**不回溯建 issue**（只在 #1 与 FIXLOG 里保留），避免 24 条噪音。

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
| `expdb_pull.py`（**不在仓库**，依赖 LK-project） | 走 LK 原始协议读任意分区（2–28 MB/s） | 需 `Z8_SN=<序列号>`；`--offset/--len`；用 `EXPdb_PULL=` 指路 |
| `xagr_parse.py` | 解 XAGR 环（全分区搜魔数，不假设落点；已处理回绕） | `python tools/xagr_parse.py <dump.bin> [--off 0x..]` |
| `xagr_copies.py` | 列副本：offset / total / build-id / 特征位 | `<dump>`；认副本靠 `(total, id)` |
| `xagr_verdict.py` | 三级判据 PASS/FAIL/**SKIP**（带反证位） | `<dump>`；回绕时 ①② 自动 SKIP |
| `par_fetch.py` | 并行下载 Release 资产 + sha256 校验 | `<tag> <文件名> <输出目录>`，默认 32 路 |
| `avb_parse.py` | 解析 vbmeta 描述符 | 描述符绝对位置 = `256+auth+descriptors_offset` |
| `preflight.sh` | 构建完成后的只读预检（commit + out.config 符号） | `<run_id> <commit8> [CONFIG_SYMBOL...]` |
| `cycle_device.sh` | 一轮完整上机（下载→erase expdb→boot→等掉电→取日志→判据） | `<run_id> <commit8> <tag>` |
| `wait_and_pull.sh` | 掉电后守护：等设备出现再取日志 | `<tag> [最长秒数]` |
| `repull.sh` | pull 失败时补救（拒绝 AEE 序列号、校验 128 MB） | `<tag>` |
| `_common.sh` | 上面几个脚本共用的片段 | 不直接执行 |

**Release 约定（2026-12-28 起）**：每个 run 一个**不可变** tag `z8-boot-<run_id>`；
`z8-boot` 只作 latest 指针，仅放 `HEAD.txt` / `SHA256SUMS.txt`。
脚本用 `_common.sh` 的 `resolve_tag` 从 run id 推 tag，不要再去下 `z8-boot` 的二进制。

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
