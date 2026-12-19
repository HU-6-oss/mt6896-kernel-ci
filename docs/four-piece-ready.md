# 四件套就绪清单（可直接照着刷）

> 更新：2026-12-19。所有产物都在 GitHub 上，**每一项都有 run id / 校验值**。

## 一、能刷的三件 + 一件不动

| # | 分区 | 文件 | 大小 | 来源 | 状态 |
|---|---|---|---:|---|---|
| 1 | `boot` | `boot_z8.img` | **14,974,506**（payload） | run `50507772008` 的 artifact `z8-kernel` | ✅ |
| 2 | `vendor_boot` | `vendor_boot_novr.img` | **89,243,648** | release `z8-vendor-boot` | ✅ 已去 vr.ko |
| 3 | `vendor_dlkm` | `vendor_dlkm_new.img` | **40 MB** | run `50514906959` 的 artifact `vendor-modules` | ✅ 539 模块，stripped |
| 4 | `dtbo` | **保持原样，不刷** | — | 分区包里的 `dtbo.img` | ⚠️ 有 vivo 签名，改了会失效 |

**`vendor_dlkm` 40 MB ≤ 原分区 46 MB** —— 这是这轮最关键的突破。

## 二、两个让体积/兼容性成立的关键修复

### ① strip debug 段：492 MB → 78 MB

```
strip 前: 492 MB
strip 后: 78 MB     ← 6.3 倍压缩
EROFS 镜像: 40 MB   ← 装进 46 MB 分区
```

内核模块默认保留 `.debug_*` 段，之前 273 MB 的镜像就是这么来的。

### ② vermagic 对齐：`7.3.0-z8+`

模块能加载的前提是 `vermagic` 与内核**完全一致**。踩了三次坑：

| 尝试 | 内核 release | 模块 release | 结果 |
|---|---|---|---|
| 初始（LOCALVERSION_AUTO 开） | `7.3.0-z8-ge952658b78ef-dirty` | `7.3.0-z8-ge952658b78ef` | ❌ 不一致 |
| 关掉 AUTO | `7.3.0-z8+` | `7.3.0-z8` | ❌ 差一个 `+` |
| **两边同一补丁（树同样 dirty）** | `7.3.0-z8+` | `7.3.0-z8+` | ✅ 一致 |

`+` 是 `scripts/setlocalversion` 对"工作区不干净"的标记；只要两边打同一个补丁，标记就一致。

## 三、刷机步骤（按这个顺序）

```bash
# 0) 备份（务必）
fastboot getvar current-slot
fastboot fetch boot        boot_stock.img
fastboot fetch vendor_boot vendor_boot_stock.img
fastboot fetch dtbo        dtbo_stock.img

# 1) 关验证（AVB 必然失效，因为我们改了分区内容）
fastboot --disable-verity --disable-verification flash vbmeta vbmeta_stock.img

# 2) 先只刷 vendor_boot —— 最小风险，验证 vr.ko 移除是否让 KSU 正常
fastboot --disable-verification flash vendor_boot vendor_boot_novr.img
fastboot reboot
#    能进系统 → 说明 vr.ko 就是冲突源（SakiSU 的结论在 Z8 上成立）
#    若仍重启 → 看 ramoops，大概率是 dm-verity-fec-vivo.ko

# 3) 再刷内核 + 模块（这才是 7.3）
fastboot --disable-verification flash boot        boot_z8.img
fastboot --disable-verification flash vendor_dlkm vendor_dlkm_new.img
fastboot reboot
```

## 四、刷完预期会怎样（先说清楚，别期待过高）

| 项 | 预期 |
|---|---|
| 内核起来 | 有希望（vermagic 已对齐） |
| 屏幕亮 | **不一定** —— 面板驱动是我们写的，时序是估的 |
| 触摸 | ❌ 不会有（驱动没写） |
| 充电 | ❌ 不会有（vivo 私有栈没移植） |
| 相机/指纹 | ❌ |
| root | ❌ `kernelsu.ko` 还编不出来（缺 10 个导出符号） |

**最可能的结局：卡在开机 logo 或早期 init。** 那时候的价值是拿到 `ramoops` 里的第一份 dmesg——
它会告诉我们内核走到哪一步、哪个模块加载失败。

## 五、产物在哪

| 产物 | 位置 |
|---|---|
| `boot_z8.img` | run `50507772008` → artifact `z8-kernel` |
| `vendor_boot_novr.img` | release `z8-vendor-boot` |
| `vendor_dlkm_new.img` | run `50514906959` → artifact `vendor-modules` |
| stock `boot.img` / `vendor_dlkm.img` | release `z8-images` |
| 全部工具 | `tools/`（vr_rmvr / repack_boot / dtbo_payload_swap / panel_init_extract） |

## 六、还没做的（都不阻塞上机）

1. `kernelsu.ko`（缺导出符号，路线已记录在 [ksu-lkm.md](ksu-lkm.md)）
2. 触摸驱动（nt36xxx 移植）
3. 充电驱动（需要真机抓寄存器）
4. 面板真实时序（需要真机读 `/sys/class/drm/*/modes`）
5. 把我们的 DTS 改进（z8-board.dtsi）打包进 vendor_boot 的 DTB
