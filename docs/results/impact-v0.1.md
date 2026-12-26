# v0.1 基线：`hy impact`（第一组数字）

> 日期：2026-12-25 · 环境：Python 3.13.13 / uv · 命令：`uv run python evals/run.py --engine static`
> 结论先说：**这还不是结论，只是仪器验收。** 只有 1 条示例任务，样本量不足以支持任何判断。

## 1. 这次跑的是什么

| 项 | 值 |
|---|---|
| 任务集 | `evals/impact/tasks.json`（1 条示例：`c2b2e90` 工具 schema 改造） |
| 引擎 | `static`（git diff + AST 反向依赖，零模型调用） |
| 基准 | `c2b2e90~1..c2b2e90`（历史区间，符号按该版本源码解析） |
| 标注 | `labels.affected` = 该提交直接改动的 5 个文件；`labels.tests` = 空 |

## 2. 结果

| 任务 | 文件 recall | 文件 precision | 测试 recall | 测试 precision |
|---|---|---|---|---|
| c2b2e90 工具兼容 openai schema 格式 | 1.00 | 0.62 | -（无标注） | - |

报告规模：变更 5 个文件 → 受影响 8 个文件 → 建议测试 0 个。

## 3. 三个可以立刻读出来的事实

1. **recall 1.00 是结构性的，不是能力。** 静态引擎把"被改的文件"直接算进受影响集合，
   而标注也正是这些文件。真正的信息在 precision：8 个受影响文件里有 3 个是依赖方
   （`core/agent.py`、`tools/builtin/calcutor.py`、`tools/builtin/search.py`），
   它们确实 import 了被改的 `tools/base.py` / `tools/registry.py`，属于"多报但合理"。
2. **precision 0.62 说明这个引擎只能当"提醒"，不能当"结论"。** 它宁可多报，
   代价是每条都要人扫一眼。这正好是评测要验证的取舍：agent 版应该用工具把
   多报的 3 个文件排掉，而不是再加更多候选。
3. **测试建议为空，且这是正确的。** 该提交早于 `tests/` 目录的出现；历史区间剪枝
   （`git ls-tree <head>`）把"今天才存在"的测试文件排除了，否则会给出一份当时跑不了的清单。

## 4. 已知偏差（必须写在数字旁边）

| 偏差 | 影响 | 什么时候修 |
|---|---|---|
| 依赖边来自**当前工作区**的 AST，不是历史版本的 AST | 老提交的依赖关系可能比当时更密/更疏 | 需要更准的历史评测时，用 `git worktree` 建临时索引 |
| 只解析 Python | 非 Python 文件的依赖只能靠 grep | v0.3 检索章 |
| 不解析动态导入 / 字符串引用 / 配置文件里的路径 | 结构性漏报 | 靠 agent 版 grep 补，正是对照实验要测的差 |
| 任务集只有 1 条 | 任何均值都没意义 | 人工标注 10 条后重跑 |
| agent / hybrid 未跑 | 无对照组 | 配好 `.env` 后跑同一任务集 |
| agent 只跑了 2 次、hybrid 未跑 | 分不清"能力"和"抽样噪声" | 标注 10 条后三档各跑 2 次 |

## 5. 第一次真实 agent 运行（同一任务，两引擎对照）

> 日期：2026-12-26 · 模型：`deepseek-v4.1-flash-1017`（阿里云 token-plan）
> 任务：同上一条 `2f7fa1e~1..2f7fa1e`（新增标注器 + 补一个真实执行测试，共 7 文件 500 行）
> 这是 `.env` 配好后的第一次真实调用，跑了两遍（模型有随机性，单跑不能下结论）。

### 5.1 结果

| 引擎 | 文件 recall | 文件 precision | 测试 recall | 测试 precision | 耗时 | token | 工具调用 |
|---|---|---|---|---|---|---|---|
| static | 1.00 | 1.00 | **0.50** | 1.00 | 0.7 s | 0 | 0 |
| agent（第 1 次） | 1.00 | 1.00 | **1.00** | **0.50** | 48.7 s | 156,331 | 23（100% 成功） |
| agent（第 2 次） | 1.00 | 1.00 | **1.00** | **1.00** | 34.8 s | 110,218 | 22（100% 成功） |

标注真值：`tests` = `test_annotate.py` + `test_readonly_tools.py`（改了哪个测试文件，就得跑它）。

### 5.2 trace 归因（第 1 次 / 第 2 次）

| 项 | 第 1 次 | 第 2 次 |
|---|---|---|
| stop_reason | completed | completed |
| LLM 调用 / 工具轮次 | 11 / 10 | 10 / 9 |
| tool_result 占比 | **76.8%**（8,520 tok/轮） | **72.5%**（6,551 tok/轮） |
| tools schema 占比 | 12.3%（1,363 tok/轮） | 15.1%（1,363 tok/轮） |
| system 占比 | 4.4%（493 tok/轮） | 5.5%（493 tok/轮） |
| 最慢工具（P95） | run_tests 2.3 s | run_tests 2.4 s |
| LLM 延迟 P50 / P95 | 2,532 / 9,754 ms | 2,552 / 9,301 ms |

### 5.3 四个能直接读出来的事实

1. **agent 补上了 static 的结构性漏报，这是第一个正收益。** static 的 `tests_for` 只会
   顺着"被改模块 ← 测试文件"的依赖边找；这次改的**就是测试文件本身**，所以
   `test_readonly_tools.py` 永远进不了候选。agent 读 diff 就发现了。这条是 static 的
   失效边界，不是调参能修的。
2. **但收益不稳定：一次多报 2 个测试（`test_impact.py`、`test_repo_index.py`），一次零误报。**
   两次的 affected 完全一致，差别只在"要不要顺手把依赖被改模块的测试也列上"。
   结论：impact 评测必须多次取样或固定 temperature，单跑一次的数字不能进结论。
3. **成本差 50–100 倍，钱几乎全花在工具结果上。** 0.7 s / 0 token vs 35–49 s / 11–15.6 万 token；
   其中 `tool_result` 占 72–77%、工具 schema 固定吃 1,363 tok/轮（12–15%）。
   这就是 v0.2 压缩（s05）该动的地方，不是 system prompt（4–6%）。
4. **工具层没问题：22–23 次调用 100% 成功、0 次被策略拒绝。**
   之前担心的"schema 双层有损转换"（s08）在真实调用里没有暴露——先不改，留证据。

### 5.4 这一轮顺手修掉的三个洞（都是真实运行逼出来的）

| 洞 | 症状 | 修法 |
|---|---|---|
| trace 只记结果不记动机 | 撞 `max_rounds` 时无法回答"模型在干什么" | `llm_call` 事件加 `content`/`tool_names`，`tool_result` 加 `args` 预览 |
| `rounds` 多算一轮 | 传 `--max-rounds 6` 报 `rounds=7` | 先判 `rounds >= max_rounds` 再自增 |
| agent 报告不填 `changed` | 明明改了 7 个文件，报告写"变更文件（0）" | `changed` 由 git 决定，不让模型复述；hybrid 解析失败时回退 static 结果 |

另有一个探针缺陷：`max_tokens=32` 时模型把预算全花在推理上、`content` 为空（`finish_reason=length`）。
连通性测试的预算已提到 300，并写明原因。

## 6. 下一组数字怎么来

```bash
# 1) 生成候选（commit 列表 + 变更文件，labels 留空）
uv run python evals/gen_tasks.py --count 10

# 2) 先读 docs/annotation.md 定标准，再用标注器逐条 y/n（预计 1 小时）
uv run python evals/annotate.py --only-unlabelled

# 3) 三档引擎跑同一批任务
uv run python evals/run.py --engine static --out evals/impact/results-static.json
uv run python evals/run.py --engine agent  --out evals/impact/results-agent.json
uv run python evals/run.py --engine hybrid --out evals/impact/results-hybrid.json
```

判据（来自 `docs/product.md`）：文件 recall ≥ 0.80、precision ≥ 0.60、测试漏测率 ≤ 0.10。
**如果 agent 版没能在同一 precision 下把 recall 提到 static 之上，说明工具调用这层
在这个任务上没有价值——那就该改机制，而不是继续加工具。**
