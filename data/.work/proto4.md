# PROTOCOL — 取证与构建规程

> 本文件是**操作手册**，不是变更记录。台账在 `docs/FIXLOG.md`。
> 从 FIXLOG §5/§7/§8/§9/§10/§11/§13 搬来，内容未删改。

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

---

## 14. 改 ramdisk 重打包（early adbd 用）

**格式必须保持 lz4 legacy**：原厂 boot.img 的 ramdisk 是 `02 21 4C 18` + 每块 `[u32 块长][块]` +
`0xFFFFFFFF`（内核 `lib/decompress_unlz4.c` 就按这个语义解）。
实测把 ramdisk 换成**未压缩 cpio** 会让设备直接挂死（`fastboot boot` OKAY 之后既无 adb 也无
fastboot，103 秒无响应，只能长按电源），所以不要图省事。

两个坑（都已固化进 `tools/boot_ramdisk.py`）：

1. 原厂镜像里那个 u32 与真实块长不完全一致（0x158246 vs 实际 1,409,606），
   解码要能容忍：先按块解，失败再整段解。
2. python-lz4 的 `compress()` **默认带 4 字节长度前缀**（`store_size=True`），
   必须传 `store_size=False`，否则编出来的块自己都解不回去（报 corrupt input）。

用法：

```
python tools/boot_ramdisk.py <boot.img> ls
python tools/boot_ramdisk.py <boot.img> repack out.img --compress lz4-legacy     --set init.rc <本地 init.rc> --append prop.default <本地 props>
```

`--set` 可新增或替换条目（新增默认 mode 0755）；`--append` 追加到已有文件。
产物是**可 fastboot boot 的 boot.img**，不需要走 CI 构建——ramdisk 改动本地即可迭代。

### 10.1 ccache 实测（2026-12-28，两次构建）

| run | commit | `out/` 缓存 | 编译 Image.gz | ccache 命中 |
|---|---|---|---|---|
| `52231756861` | `23894e11` | **命中** | **26 分 20 秒** | 52 / 3312（1.57%） |
| `52232542848` | `a72ce063` | 未命中 | **20 分 01 秒** | 52 / 3312（1.57%） |
| `52235697416` | `03e7c114` | **命中** | **46 秒** | **163 / 173（94.22%）** |

两条结论都不符合直觉，必须记下来：

1. **`out/` 缓存命中反而更慢**（26m20 > 20m01）。原因是这一轮把 `CC` 从
   `/usr/lib/llvm-18/bin/clang` 换成了 `$HOME/ccw/clang`（masquerade），make 看到命令行变了，
   所有 `.cmd` 失效 → 照样全量重编，还先付了恢复缓存的时间。
   **推论：改了编译命令就等于放弃 `out/` 缓存，别把它算进加速。**
2. 这两次都是**冷 ccache**（1.57%），差异只反映 `out/` 重建成本，**不能**当作 ccache 的收益。
   要衡量 ccache，必须比较"同一棵树、ccache 已预热"的那一次。

接入是否成功的判据（缺一不可）：

```
使用 ccache（masquerade）: /home/runner/ccw/clang -> /usr/bin/ccache
Cacheable calls: 3312 / 3561 (93.01%)
```

前者证明 CC 是单 token 且指向 ccache，后者证明绝大多数编译单元真的经过了 ccache。
早期两次失败分别是"runner 没装 ccache"和"CC 含空格被 make 拆词"，都不会有这两行。

**三次放在一起才看得懂**：

- 第 1、2 次都是**冷 ccache**（1.57%）：第 1 次 `out/` 命中却仍全量（CC 命令行变了）、
  第 2 次 `out/` 未命中——所以两次都是 20 分钟量级，差别只来自缓存恢复开销。
- 第 3 次：`out/` 命中 **且** ccache 已预热（94.22%），编译 **46 秒**。
- 也就是说：**只有 CC 稳定 + ccache 预热之后，加速才出现**；`out/` 命中本身不保证任何东西。
- 已补测的一格（**这才是干净对照**）：`out/` 未命中（改 `patches/`）+ 热 ccache：

  | run | 场景 | 编译耗时 | ccache |
  |---|---|---|---|
  | `52232542848` | out/ 未命中 + **冷** ccache | **20 分 01 秒** | 1.57% |
  | `52242385527` | out/ 未命中 + **热** ccache | **1 分 57 秒** | **99.76%** |

  两者输入条件相同（都改了 `patches/`），唯一差别是 ccache 是否预热 ⇒ **10 倍差距**。
  这就是"改补丁后构建要多久"的真实答案：约 2 分钟，不再是 20 分钟。

**所以判断"构建变快了没有"，必须同时报三件事**：`out/` 是否命中、ccache 命中率、编译耗时。
只报其中一项都会得出错误结论（本轮的 26m20 与 46s 就是同一个缓存策略下的两个极端）。
