# 7.3 内核 bring-up 交接（iQOO Z8 / MT6896 / PD2314）

> 写于 2026-12-27 15:3x UTC。**中性记录**：只写事实、当前判断、已验证与未验证的边界，
> 以及我的运作流程和犯过的错。不写"取得了重大进展"这类评价性内容。
> 配套：`docs/FIXLOG.md`（变更台账：现行状态 + 索引表 + 已推翻）、`docs/PROTOCOL.md`（取证与构建规程）、
> Issue #1（每轮证据与结论）、`.github/ISSUE_TEMPLATE/round.yml`（每轮记录的表单，缺证据锚点不能提交）。

---

## 1. 一句话状态（2026-12-28 01:5x UTC 更新）

**已达成的**：7.3 内核能跑完初始化、进入 userspace、**UFS 控制器与 SCSI 盘枚举成功**、
`/dev/block/by-name/*` 存在、`super` 的动态分区能被 liblp 读出并映射成 dm 设备、
erofs 能挂载（实测 `Created logical partition cust_a on device /dev/block/dm-2` +
`erofs (device dm-2): mounted with root inode @ nid 39`，vgc_a/dm-3 同样）。

**未达成的**：设备最终停在 **recovery**（`recovery: Starting recovery`），
recovery 干完活就 `reboot: Restarting system`，同一份日志里循环 7 次，进不到正常系统。
正在验证的手段：把 `androidboot.force_normal_boot=1` 追加进内核内置 cmdline（commit `452bc39d`），
让 first-stage init 走正常启动。属诊断开关，不是最终形态。

**目标**（init 挂载 super/system 并进 Android）**仍未达成**，但卡点已从"内核侧无驱动"前移到
"userspace 启动模式 + vendor 模块"这一层。

## 2. 设备与环境

| 项 | 值 |
|---|---|
| 机型 | iQOO Z8 / PD2314 / MT6896（DTB 自称 MT6895） |
| LK fastboot 序列号 | `10AE4Y0MDE000BL` |
| AEE 环境序列号 | `0123456789ABCDEF`（与上者不同，混用会导致读分区失败） |
| `boot_a` | 原厂 5.10，**从未写入** |
| `lk_a` | lk-forge 的 `4ffe8c2a…`（含 `fastboot boot` 分发修复） |
| `lk_b` / `preloader` / LK 本体 / SLTX 槽包 | **未触碰** |

**铁律**：只用 `fastboot boot` 验证；不写 `boot_a`；不碰上述分区；禁 `fastbootd`。
`boot` 命令只在冷启动注册——`fastboot reboot-bootloader` 是热复位，之后 `boot` 会 `unknown command`。
正确做法是 `adb reboot bootloader`。

---

## 3. 因果链（每一环都标了出处，便于复核/推翻）

```
12 个时钟 provider 是 =m（缺少驱动）
   ↓  fw_devlink 默认 ON：FW_DEVLINK_FLAGS_ON 含 DL_FLAG_AUTOPROBE_CONSUMER
power-controller@1c001000 (scpsys) 不被 probe（因此一条 mtk-scpsys 日志都没有）
   ↓  of_genpd_add_provider_onecell 未执行
<&scpsys 2> 无法解析（ufshci 的 power-domains）
   ↓
ufshci 也不被 probe（因此 ufshcd 一行日志都没有）
   ↓
无 /dev/block → init 轮询 10 s 后 "Failed to mount required partitions early" → panic → 15 s 重启
```

| 环节 | 证据出处 |
|---|---|
| 12 个 provider 为 `=m` | `d90901fb` 的 `out.config`：`CONFIG_COMMON_CLK_MT6895_{CAM,IMG,MMSYS,MDPSYS,VCODEC}=m` |
| fw_devlink 默认 ON | 本树 `drivers/base/core.c:1722/1727`，`early_param("fw_devlink")` 未被 cmdline 覆盖 |
| scpsys 未进 probe | `#18` 副本无 `Subsys clk get fail`、有 `drv=NONE`、`links_status=1`；同级别 `SCSI subsystem initialized` 在日志里，故不是日志级别问题 |
| 原厂为何不受影响 | `adb shell ls /sys/bus/platform/drivers/mtk-scpsys-mt6895/` → `module -> …/mtk_scpsys_mt6895`，靠 userspace 加载模块 |
| ufshci 的电源域 | 原厂 DT `ufshci@112b0000`：`power-domains = <0x4 0x2>`，`0x4` = `/soc/power-controller@1c001000` 的 phandle |
| 挂载链路配置已齐 | `SCSI_UFSHCD` / `BLK_DEV_DM` / `DM_VERITY` / `F2FS` / `EXT4` / `EFI_PARTITION` / `BLK_DEV_INITRD` / `ANDROID_BINDERFS` 全 `=y` |

**已被我自己推翻的假设**（不要重复尝试）：

- 「ufshci 缺 regulator（`0005` 补丁）」——`mfd-core.c` 的 `Failed to locate of_node` 打印在
  `parent->of_node` 非空的判断块内，出现即证明父节点存在；且 regulator 核用 `config->dev`，
  配合 `.regulators_node`/`.of_match` 本就能解析。`0005` 是空操作。
- 「KASLR 撞保留块」「40 秒是 TOPRIGU 硬件看门狗」「DM_LINEAR 符号缺失」——见 FIXLOG §2。
- 「`loglevel=4` 能腾出环空间」——实测 `total` 反升，`loglevel` 只压 console。

---

## 4. 当前在飞（接手时先确认这两项）

| 项 | 状态 |
|---|---|
| 构建 `52127681627` / commit `07ba12ad` | **success**；`PREFLIGHT=PASS`，6 个 provider 全 `=y` |
| 上机回路（`.work/run_cycle_v2.sh 52127681627 fix2 07ba12ad`） | 写此文档时正在下载产物，之后自动：原厂复位 → 冷启 bootloader → `fastboot boot` → 取 expdb → 出三级判据 |
| 设备当前 | LK fastboot（`10AE4Y0MDE000BL`）或回路控制中 |

**三级判据**（`tools/xagr_verdict.py` 已实现，带反证位）：

1. `mtk-scpsys-mt6895 … registered N power domains`，或 `XAGA-LINK scpsys` 的供应商全部 `drv!=NONE`；
2. `phys node not found`（证明 ufs-mediatek 的 probe 真被调用）/ `ufshcd` / `scsi host`；
3. `/dev/block` 与 init 分区出现，不再 `Failed to mount required partitions early`。

---

## 5. 我的运作流程（供接手者复用或改写）

### 5.1 取证回路

1. 读分区：`Z8_SN=<序列号> python tools/expdb_pull.py expdb <out>.bin --offset 0 --len 0x8000000`
   —— 官方 CLI 的 `fetch` 被 `max-fetch-size` 预检堵死，不可用。
2. 列副本：`python tools/xagr_copies.py <dump>`，按 **(total, build-id)** 认本次构建。
3. 判据：`python tools/xagr_verdict.py <dump>`。
4. 早期内核日志在 XAGR 环（DRAM `0x7ffbf000`，正文 `+0x2000` 长 `0xE000`），扛复位，由 LK `PL_LOG_STORE` 写回 expdb。
5. `PL_LOG_STORE` 连续约 10 次未进系统会暂停写 expdb —— 用原厂 `z8-dump/boot.img` 启动一次系统即可恢复。

### 5.2 每轮纪律（我给自己定的，实际执行过）

- 一次只改一个变量；改前先做能推翻它的静态核对；
- 结论必须带证据；被推翻的结论**不删**，标日期与推翻依据；
- 每轮记录三处：`docs/FIXLOG.md` 索引表一行、Issue #1 一条评论（用 `轮次记录` 表单）、commit body 四段；
- 发车前预检：核对 Release 的 `HEAD.txt` 是本次 commit，且 `out.config` 里改动涉及的符号真的落地
  （`PREFLIGHT=PASS/FAIL`）。符号没变就不发车。

### 5.3 等待与自动化的教训

- 等待构建的循环**必须按最坏情况给预算**。我第一版写死 25 分钟，三份并发全量编译时超时，
  且超时被误判成"构建失败"，白丢一轮。现为 80 分钟 + 独立退出码。
- 长等待要做成后台进程，不要用回合轮询。

---

## 6. 工具清单（`.work/` 是会话内脚本，`tools/` 是长期工具）

| 工具 | 用途 | 关键坑 |
|---|---|---|
| `tools/expdb_pull.py` | 按 LK 原始协议读分区 | 需 `Z8_SN`；为空时**静默回落** AEE 序列号 → 失败 |
| `tools/xagr_copies.py` | 列副本，输出 build-id | `#N` 会重复，不能当身份 |
| `tools/xagr_verdict.py` | 三级判据 PASS/FAIL（带反证位） | — |
| `tools/par_fetch.py` | 并行下载产物 | 单流仅 20~34 KB/s；`gh run download` 在 Windows 上会卡死 |
| `tools/push_via_api.py` | git 协议不通时用 API 提交 | 只提交点名的文件 |
| `.work/preflight.sh` | 构建后立即核对符号 | — |
| `.work/run_cycle_v2.sh` | 完整上机回路 | 发车前校验 `HEAD.txt` |
| `.work/repull.sh` | pull 失败时补救 | 显式拒绝 AEE 序列号；校验 134217728 字节 |

网络事实：`github.com` 直链不通，`api.github.com` 可用；`System.map`（7 MB）下载会超时，不作常规预检。

---

## 7. 我犯过的错（失效模式，按出现顺序）

| 失效模式 | 具体表现 | 本来如何 2 分钟内避免 |
|---|---|---|
| 用假设代替验证就写补丁 | `0005` 基于"regulator 链断了"，实际链是通的 | 读 `mfd-core.c` 那行 `pr_warn` 的所在块 + `of_regulator.c` 用 `config->dev` |
| 生成代码的转义 | `0006` 里 `\n` 经 JSON→shell→python 三层转义变成真换行，整轮编译失败 | 提交前对含反斜杠的行打 `repr` |
| 把弱标识当身份 | 用 `#N` 认副本 | 用 build-id；`PROTOCOL.md` §7 有基线表做法 |
| 等待预算拍脑袋 | 25 分钟超时被当成构建失败 | 按并发构建实测给余量 |
| 环形缓冲按线性读 | 日志回绕后会把"没看到"误判成"没发生" | 按 `cursor` 回绕取正文（已修） |
| 在没有日志时推断"卡在哪一层" | 早期把 panic 前的复位猜成 `setup_arch` | 没日志就不下"早期/后期"判断 |

**共同点**：都是"在没有观测的情况下先动手"。我的静态源码核对成本极低，却常常是在失败之后才做。

---

## 8. 交给接手者的决策点

1. **若三级判据 ① 通过（scpsys 注册成功）但 ② 不过**：预期失败是 `ufshcd-mtk … failed with error -110`
   （link start 超时，`#10` 上见过同样的 -110）。此时应查 PHY/时钟率/`freq-table-hz`（原厂 DT 里该属性全为 0），
   而不是再回配置层。
2. **若 ① 仍不过**：说明"12 个 provider 内建"这个判断有旁路未考虑。需要复核：
   `of_genpd_add_provider_onecell` 是否由别的驱动做了、`fw_devlink` 是否被某处置为 permissive、
   `mtk-scpsys-mt6895` 的 `.of_match` 是否真的匹配该 DT 节点。
3. **构建加速**：已加 ccache（`PROTOCOL.md` §10）。**不要**为了提速给 `out/` 缓存加 `restore-keys`——
   压平 mtime 之后撤回补丁会静默复用旧 `.o`，产出错误内核（`#17` 就是这么来的）。

---

## 9. 不要做的事

- 不要写 `boot_a`、不要碰 `lk_b`/`preloader`/LK 本体/SLTX 槽包、不要进 `fastbootd`；
- 不要用 `fastboot flash` + `--disable-verification`；
- 不要按文件偏移或 `#N` 选日志副本；
- 不要在 Windows 上用 `gh run download`（会卡死），用 `tools/par_fetch.py`；
- 不要把"配置改了"当成"改动生效了"——看 `out.config`；
- 不要在日志缺失时推断层次，先补观测手段。


---

## 10. 更新记录（2026-12-28）

### 10.1 取证必须先掉电（这条最容易误判，务必先读）

内核的 XAGR 环**只在掉电冷启动后被 preloader 搬进 expdb**（`early_save_pllog`）。
`fastboot boot` 失败后由 LK 自行复位，preloader 不重跑，所以**永远等不到新日志**——
连续 boot 六七次都刷不出新副本时，不要怀疑"`PL_LOG_STORE` 停写了"，要掉电。

干净的单次取证流程：

```
fastboot erase expdb
fastboot boot <img>
<长按电源 10 秒掉电，再开机>
python tools/expdb_pull.py expdb <out>.bin --offset 0 --len 0x8000000
python tools/xagr_copies.py <out>.bin
```

`erase expdb` 只清日志分区，实测清完前 1 MB 全零、XAGR 计数 0，所以库里只会有本次那一份，
不需要靠 build-id 排除历史。

### 10.2 环容量是硬约束

`XAGA_MRDUMP_SZ = 0x10000`（头 0x2000 + 环 0xE000），**没有余量可扩**。
一次完整启动实测写出 157087 字节，是环容量的 2.7 倍 ⇒ **早期日志必然被覆盖**。
所以要看清早期事件，只能减少日志量（例如在 writer 里过滤 `init:`/`libprocessgroup:` 刷屏），
不能指望加环。判据工具在 `total > 环容量` 时会把 ①② 标为 SKIP，别把 SKIP 当 FAIL 读。

### 10.3 模块兼容性（决定"完美启动"的距离）

仓库 `data/z8-module-symbols.json.gz` 里的普查：**274 个 vendor 模块、2788 个导入符号，
其中 131 个带 `__cfi_*`**。原厂模块 vermagic 是 `5.10.246-android12-9-…`。
vermagic 与 CRC 可以强载绕过，但 **CFI 类型哈希和函数签名 ABI 绕不过**，
强载的后果是随机内存踩踏而不是"加载失败"。第三方 TWRP 工程（`378kayden/iqoo-z8-twrp`）
也印证这一点：它把 TWRP 放进 `vendor_boot` 的 vendor ramdisk、`boot` 保持原厂 GKI 内核，
并要求 vendor_boot 内包含**全部 435 个原厂模块**——他们从不替换内核版本。

### 10.4 补丁现状

| 编号 | 内容 | 状态 |
|---|---|---|
| `0004` | 补 `clk-mt6895-mminfra` 的 Kconfig+Makefile | ✅ 已验证 |
| `0007` | 打印 scpsys/ufshci 的供应商链路 | ✅ 已验证 |
| `0008` | `ufs-mediatek` 无条件设 `UFSHCD_QUIRK_BROKEN_LSDBS_CAP` + 打印 CAP 位图 | ✅ UFS 因此通了 |
| 配置 | `CAM/MMSYS/IMG/MDPSYS/VCODEC=y` | ✅ 已验证（scpsys registered 40 power domains） |
| 配置 | `CMDLINE` 追加 `force_normal_boot=1` | ⏳ 在验 |
