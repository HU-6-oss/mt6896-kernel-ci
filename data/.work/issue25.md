### 轮次编号
25（工具/可复现/可观测那一批）

### 一句话结论
输入从此钉死可复现、判据工具有回归保护、观测搬到环外——但 ccache 两次实测数字与 early adbd 上机验证仍未闭合。

### 改动（commit / 文件）
- `28fe8822` tools/ 入库 10 个文件、Release 改每 run 不可变 tag、`.gitignore` 挡逆向材料、AGENTS §2.2 操作纪律
- `803468ab` `configs/tree.txt` + 工作流按 sha 检出、tests/run_tests.py、AGENTS §2.3
- `f23894e1` 修取树步骤的 `configs/tree.txt` 路径（该步 cwd 是仓库根，不需要 `../`）
- `a72ce063` patches/0009 环外遥测块 + tools/xagr_telemetry.py + 5 个新断言
- `2340eddd` tools/boot_ramdisk.py 支持 repack（lz4 legacy）+ PROTOCOL §14

### 证据锚点（dump sha256 前16位, XAGR 偏移, total）
- 设备侧引用：`(17f41d8b…, 0x7E76000, 77930)`（本轮唯一一次真机取证，第 23 轮那次）
- 无设备侧新增：本轮其余结论来自 CI 日志与本地自检，不含新的 dump

### 验证（命令 + 结果）
```
# 钉树（run 52230804267 取树步骤日志）
钉住的 tree sha = a4ef3a187aee785bae87a45d78301e5fc7f2eb17
检出成功（第 1 次）
tree sha = a4ef3a187aee785bae87a45d78301e5fc7f2eb17
（断言 rev-parse 一致未触发）

# 回归测试
python tests/run_tests.py   →  ALL PASS (15/15)

# lz4 legacy 往返
原厂 cpio 2,605,568 B → 编码 1,413,625 B → 解回逐字节一致

# 反证：未压缩 cpio
fastboot boot 后 103 秒内 adb=0 fastboot=0（设备挂死，只能长按电源）
```

### 结论
成立（部分子项待验）：钉树、测试、遥测块、ramdisk 工具均成立；**ccache 两次实测数字**与 **early adbd 上机**标注为待验。

### 若"已推翻"，推翻的是哪一条
无。本轮另有两处自我纠正已记入 FIXLOG §2：`#17` 陈旧 `.o` 的成因、以及"未压缩 cpio 可行"的假设。

### 涉及面
tooling / build-ci / records

### 铁律自检
- [x] 全程只用 fastboot boot 验证（本轮无分区写入）
- [x] 未触碰 boot_a / lk_b / preloader / LK 本体 / SLTX 槽包
- [x] 未使用 fastbootd
