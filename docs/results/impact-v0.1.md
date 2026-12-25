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

## 5. 下一组数字怎么来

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
