# `tests/` —— 不需要设备的验证

**跑法**：`python tests/run_tests.py`（返回码 0 = 全过）。当前 10 个断言覆盖：
未回绕/回绕的正文取法、find_copies、三级判据 PASS，以及**回绕时必须 SKIP 而不是 FAIL**。

设备只有一台，且每次验证要构建 + 上机 + 掉电。所以凡是**能离线验证的**，都必须在这里固定下来。

## 现有可测对象

| 目标 | 内容 |
|---|---|
| `tools/xagr_copies.py` | 给定 dump，副本清单（offset / total / build-id / 特征位）必须与 golden 一致 |
| `tools/xagr_verdict.py` | 三级判据 + 回绕时 ①② 必须为 `SKIP`（**不是 FAIL**） |
| `tools/xagr_parse.py` | 环形回绕取正文的顺序正确 |
| `tools/avb_parse.py` | 描述符绝对位置 = `256+auth+descriptors_offset` |
| `reverse/*/SPEC.md` | 结构体布局/状态机等可从规格推导的部分 |

## 规矩

1. **golden 数据放 `tests/data/`，用最小切片**（不要 128 MB 整分区 dump；从里面切出
   含 XAGR 头的那一段就够）。
2. 每个用例记录：输入文件 sha256、命令、期望输出。期望输出**手写或用独立方法算**，
   不许用被测工具自己生成（否则等于自证）。
3. 测试失败即视为工具坏了，先修工具再谈内核结论——这一轮的"回绕 bug"就是没有测试才拖了这么久。
