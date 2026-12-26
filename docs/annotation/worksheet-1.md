# 标注工作单

> 待标 3 条 · 判定标准 `docs/annotation.md` · 本文件只列事实（diff + 静态候选），判定由人完成

怎么交卷：把每条的「四、我的判定」填好发回，或直接在对话里回「第 1 条 affected=... tests=...」，由人转录进 tasks.json。

## 1. 2f7fa1e feat: 补标注规范与交互式标注器，并为 run_tests 工具补真实执行测试

- 区间：`2f7fa1e~1..2f7fa1e`
- 直接改过 7 个文件 · 依赖方候选 0 个 · 测试候选 1 个（另有 2 个测试文件就在 diff 里）

### 一、diff 里直接改过的文件（按规范：无条件算 affected）

#### `README.md`

````diff
--- a/README.md
+++ b/README.md
@@ -78,7 +78,16 @@ agent 手里的工具全部只读，且都过一层权限策略：
-评测：`uv run python evals/run.py --engine static`，任务集在 `evals/impact/tasks.json`（**labels 必须人工标注**）。
+评测：`uv run python evals/run.py --engine static`，任务集在 `evals/impact/tasks.json`。
+
+标注流程（**labels 必须人工定，不能交给模型**）：
+
+```bash
+uv run python evals/gen_tasks.py --count 10        # 从历史 commit 生成候选
+uv run python evals/annotate.py                    # 逐条 y/n，写回 tasks.json
+```
+
+判定标准先读 [`docs/annotation.md`](docs/annotation.md)——没有统一规范，10 条标注彼此不可比。
````

#### `chapters/README.md`

```diff
--- a/chapters/README.md
+++ b/chapters/README.md
@@ -84,8 +84,8 @@ chapters/sNN_<name>/
-**现有差距**：`evals/` 已有指标脚本与任务模板，但只有 1 条示例任务，`labels` 尚未标注，
-agent / hybrid 两档还没有基线数字。
+**现有差距**：`evals/` 已有指标脚本、任务模板、标注规范（`docs/annotation.md`）与标注器，
+但只有 1 条示例任务，真实 `labels` 尚未标注，agent / hybrid 两档还没有基线数字。
```

#### `docs/annotation.md`

```diff
--- /dev/null
+++ b/docs/annotation.md
@@ -0,0 +1,92 @@
+# 标注规范：什么算「受影响」
+
+> 这份文件比标注本身重要。没有它，10 条标注彼此不可比，算出来的 recall 是噪声。
+> 标完 3 条就回头读一遍，确认自己前后一致。
+
+## 1. 两个字段
+
+`labels.affected` —— 这次改动会让**哪个文件需要人去改、去验、去读**。
+`labels.tests` —— 哪个**测试文件**能覆盖这次改动的行为。
+
+注意：`affected` 不是「diff 里出现的文件」，那只是起点。
+
+## 2. affected 的判定顺序
+
+对每个候选文件问三个问题，任一为「是」就算：
+
+1. **会不会编译/导入失败？** 被删掉的符号、改了的函数签名、改了的必填参数。
+2. **行为会不会变？** 调用方依赖旧的返回值/异常/副作用（哪怕签名没变）。
+3. **描述会不会过期？** 文档、注释、示例、配置里写着旧行为的。
+
+## 3. 包含 / 不包含
```

#### `docs/results/impact-v0.1.md`

```diff
--- a/docs/results/impact-v0.1.md
+++ b/docs/results/impact-v0.1.md
@@ -48,7 +48,8 @@
-# 2) 人工补全每条的 labels.affected / labels.tests（预计半天，不能交给模型）
+# 2) 先读 docs/annotation.md 定标准，再用标注器逐条 y/n（预计 1 小时）
+uv run python evals/annotate.py --only-unlabelled
```

#### `evals/annotate.py`

```diff
--- /dev/null
+++ b/evals/annotate.py
@@ -0,0 +1,222 @@
+"""交互式标注器：把「读 diff + 想依赖」压缩成「扫一眼 + 回 y/n」
+
+它只做减负，不做判断：
+- 候选来自静态引擎（变更文件、依赖方、测试），只用来提醒你「仓库里还有这些文件」；
+- 判定标准写死在 `docs/annotation.md`，脚本不替你决定；
+- 每条都能 `s` 跳过、`+ path` 手动补静态引擎漏掉的文件（非 Python、文档）。
+
+为什么必须先有规范再标注：10 条标注如果判定松紧不一，算出来的 recall 是噪声。
+
+用法：
+    uv run python evals/gen_tasks.py --count 10
+    uv run python evals/annotate.py                 # 逐条标注
+    uv run python evals/annotate.py --only-unlabelled --max 3
+"""
+from __future__ import annotations
+
+import argparse
+import json
+import sys
+from datetime import date
+from pathlib import Path
```

#### `tests/unit/test_annotate.py`

```diff
--- /dev/null
+++ b/tests/unit/test_annotate.py
@@ -0,0 +1,155 @@
+"""标注器：候选生成、交互决策、写回、跳过与手动补充"""
+import json
+
+import evals.annotate as annotate
+
+CORE = "def add(a, b):\n    return a + b\n"
+USE = "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n"
+TEST = "from pkg.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
+
+
+def seed(repo):
+    repo.write("pkg/__init__.py", "")
+    repo.write("pkg/core.py", CORE)
+    repo.write("pkg/use.py", USE)
+    repo.write("tests/test_core.py", TEST)
+    repo.commit("init")
+    repo.write("pkg/core.py", CORE.replace("a + b", "b + a"))
+    repo.commit("swap")
+    return {"name": "swap", "base": "HEAD~1..HEAD", "labels": {"affected": [], "tests": []}}
+
+
```

#### `tests/unit/test_readonly_tools.py`

```diff
--- a/tests/unit/test_readonly_tools.py
+++ b/tests/unit/test_readonly_tools.py
@@ -7,6 +7,7 @@ from hy_agent.tools.builtin.readonly import (
+    RunTestsTool,
@@ -103,6 +104,22 @@ async def test_git_tools_work(git_repo):
+async def test_run_tests_really_executes_and_collects(git_repo):
+    """run_tests 是「该跑哪些测试」的验证工具，必须真跑一次，而不是只有单测断言它的参数"""
+    repo = git_repo
+    repo.write("tests/test_ok.py", "def test_ok():\n    assert 1 + 1 == 2\n")
+    repo.commit("add test")
+    tool = RunTestsTool(Workspace(repo.root))
+
+    run = await tool.execute(targets=["tests/test_ok.py"])
+    assert "exit=0" in run
+    assert "1 passed" in run
+
+    collect = await tool.execute(targets=["tests/test_ok.py"], collect_only=True)
+    assert "test_ok" in collect
+    assert "passed" not in collect
+
+
```

### 三、静态候选：测试（跑它能发现这次改动的错误吗）

- `tests/unit/test_annotate.py` ← **它本身就在 diff 里**（规范 §4：改了测试就得跑它，静态引擎不会把它列进候选）
  - test_candidates_split_changed_and_dependents
  - test_worksheet_lists_facts_and_leaves_judgement_blank
  - test_annotate_accepts_everything
  - test_annotate_rejects_everything_but_keeps_changed
  - test_annotate_supports_extra_files
  - test_annotate_can_skip
  - test_select_all_remaining
  - test_preview_and_evidence

- `tests/unit/test_readonly_tools.py` ← **它本身就在 diff 里**（规范 §4：改了测试就得跑它，静态引擎不会把它列进候选）
  - test_read_file_has_line_numbers
  - test_read_file_range_and_errors
  - test_read_file_rejects_escape
  - test_list_dir_skips_noise_dirs
  - test_grep_returns_path_line_and_reports_miss
  - test_grep_rejects_bad_regex
  - test_bash_tool_refuses_write_commands
  - test_bash_tool_runs_read_only_command

- `tests/unit/test_annotate.py`
  - test_candidates_split_changed_and_dependents
  - test_worksheet_lists_facts_and_leaves_judgement_blank
  - test_annotate_accepts_everything
  - test_annotate_rejects_everything_but_keeps_changed
  - test_annotate_supports_extra_files
  - test_annotate_can_skip
  - test_select_all_remaining
  - test_preview_and_evidence

### 四、我的判定（一行一个路径，空格分隔；没有就留空）

affected:

tests:

## 2. ac4351d feat: 补齐运行时可观测字段并新增 hy trace 聚合报表（成本/延迟/工具质量/上下文归因）

- 区间：`ac4351d~1..ac4351d`
- 直接改过 8 个文件 · 依赖方候选 5 个 · 测试候选 6 个（另有 2 个测试文件就在 diff 里）

### 一、diff 里直接改过的文件（按规范：无条件算 affected）

#### `.gitignore`

```diff
--- a/.gitignore
+++ b/.gitignore
@@ -31,6 +31,7 @@ ENV/
+traces/
```

#### `README.md`

````diff
--- a/README.md
+++ b/README.md
@@ -80,6 +80,22 @@ agent 手里的工具全部只读，且都过一层权限策略：
+### 看它跑得怎么样
+
+```bash
+uv run hy impact --base HEAD~1 --engine agent --trace traces/run.jsonl
+uv run hy trace traces/run.jsonl                                # 成本 / 延迟 / 工具质量 / 上下文归因
+uv run hy trace traces/run.jsonl --price-in 1 --price-out 2     # 按每百万 token 单价估算成本
+```
+
+`--trace` 写的是 jsonl 事件流（`run_start` / `llm_call` / `tool_result` / `run_end`），
+`hy trace` 把它聚合成四张表：总览、停止原因分布、上下文归因（system / tools / history /
+tool_result / current_input 各占多少）、工具质量（成功率、拒绝、超时、P50/P95）。
+
+字段名对齐 OpenTelemetry GenAI 语义约定，将来接 Jaeger / Langfuse 只需加一个 exporter。
+为什么现在不上 SigNoz：单用户、跑 CLI、一天几十次调用，一张表比一棵 span 树更快回答
+"这次 run 贵在哪、慢在哪、败在哪"；等 v0.4 无人值守巡检再评估后端。
+
@@ -149,7 +165,8 @@ src/hy_agent/
-├── cli.py        `hy` 命令行入口
+├── cli.py        `hy` 命令行入口（impact / trace）
+├── trace.py      jsonl 事件流聚合：成本 / 延迟 / 工具质量 / 上下文归因
````

#### `chapters/README.md`

```diff
--- a/chapters/README.md
+++ b/chapters/README.md
@@ -63,9 +63,11 @@ chapters/sNN_<name>/
-但还没有"字符估算 vs 真实 token"的校准表，失败调用也不计入成本。
+`hy trace` 能把事件流聚合成报表；但还没有"字符估算 vs 真实 token"的校准表，
+失败调用也不计入成本。
-**产出**：`context/tokenizer.py`（估算 + 校准表）、`context/budget.py`（归因报告）、`traces/*.jsonl`。
+**产出**：`context/tokenizer.py`（估算 + 校准表）、`context/budget.py`（归因报告，已完成）、
+`trace.py` + `hy trace`（事件流聚合，已完成）、`traces/*.jsonl`。
```

#### `src/hy_agent/cli.py`

```diff
--- a/src/hy_agent/cli.py
+++ b/src/hy_agent/cli.py
@@ -47,6 +47,18 @@ def build_parser() -> argparse.ArgumentParser:
+
+    trace = sub.add_parser(
+        "trace", help="聚合 jsonl 事件流：成本 / 延迟 / 工具质量 / 上下文归因"
+    )
+    trace.add_argument("path", help="事件流文件（hy impact --trace 产出的 jsonl）")
+    trace.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
+    trace.add_argument(
+        "--price-in", type=float, default=0.0, help="输入 token 单价（每百万），用于估算成本"
+    )
+    trace.add_argument(
+        "--price-out", type=float, default=0.0, help="输出 token 单价（每百万），用于估算成本"
+    )
@@ -125,12 +137,35 @@ def _print_report(report, *, as_json: bool) -> None:
+def _run_trace(args) -> int:
+    from .trace import load_events, summarize
+
+    path = Path(args.path)
+    if not path.exists():
+        print(f"[hy] 找不到事件流文件：{path}", file=sys.stderr)
+        return 2
+
```

#### `src/hy_agent/core/runtime.py`

```diff
--- a/src/hy_agent/core/runtime.py
+++ b/src/hy_agent/core/runtime.py
@@ -145,10 +145,38 @@ class AgentRuntime:
+        run_started = time.monotonic()
+            # 记录"这次请求长什么样"：token 花在 system / 工具 / 历史 / 当前输入 各多少
+            budget = {}
+            try:
+                # 局部导入：core ↔ context 存在潜在环，放到运行期再解析
+                from ..context.budget import budget_report
+
+                budget = budget_report(messages, tools).categories
+            except Exception:  # 归因失败不能影响主流程
+                budget = {}
+
+            started_call = time.monotonic()
-            self._emit(events, "llm_call", round=rounds + 1, ok=bool(response))
+            latency_ms = int((time.monotonic() - started_call) * 1000)
+            call_usage = (response or {}).get("usage") or {}
+
+            self._emit(
+                events,
+                "llm_call",
+                round=rounds + 1,
+                ok=bool(response),
```

#### `src/hy_agent/trace.py`

```diff
--- /dev/null
+++ b/src/hy_agent/trace.py
@@ -0,0 +1,286 @@
+"""Trace 聚合：把一次运行的事件流变成一张能读的表
+
+为什么不直接上 Jaeger / SigNoz：这两者解决的是"多实例、跨服务、找人"的问题；
+现在要回答的是"这次 run 贵在哪、慢在哪、败在哪"，一张表比一棵 span 树更快。
+但**字段名按 OpenTelemetry GenAI 语义约定命名**（`gen_ai.request.model`、
+`gen_ai.usage.input_tokens` 一类，该约定仍在演进），将来接后端只需加 exporter。
+
+输入：`hy impact --engine agent --trace traces/xxx.jsonl` 产出的 jsonl 事件流。
+输出：Markdown 表格（总览 / stop_reason 分布 / 每轮 token / 工具质量）。
+"""
+from __future__ import annotations
+
+import json
+from collections import Counter
+from dataclasses import dataclass, field
+from pathlib import Path
+from typing import Dict, Iterable, List, Optional, Union
+
+CATEGORIES = ("system", "tools", "history", "tool_result", "current_input")
+
+
```

#### `tests/unit/test_runtime.py`

```diff
--- a/tests/unit/test_runtime.py
+++ b/tests/unit/test_runtime.py
@@ -182,6 +182,39 @@ async def test_long_tool_result_is_truncated():
+async def test_events_carry_observability_fields():
+    """trace 里的字段就是监控能看到的全部：少了哪个，报表就瞎一块"""
+    from hy_agent.trace import summarize
+
+    llm = FakeLLM(
+        [
+            tool_round(usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}),
+            final_round("完成", usage={"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11}),
+        ]
+    )
+    llm.model = "fake-model"
+    runtime, context = make_runtime(llm, tools=[EchoTool()])
+
+    result = await runtime.run(context, "跑一下")
+
+    calls = [e for e in result.events if e["type"] == "llm_call"]
+    assert calls and calls[0]["model"] == "fake-model"
+    assert "latency_ms" in calls[0]
+    assert calls[0]["budget"]["current_input"] > 0
+    assert calls[0]["prompt_tokens"] >= 0
+
```

#### `tests/unit/test_trace.py`

```diff
--- /dev/null
+++ b/tests/unit/test_trace.py
@@ -0,0 +1,155 @@
+"""Trace 聚合：括号里的每一个数字都要能被这一个测试解释"""
+import json
+
+from hy_agent.cli import main
+from hy_agent.trace import load_events, percentile, summarize
+
+BUDGET_1 = {"system": 500, "tools": 300, "history": 100, "tool_result": 0, "current_input": 100}
+BUDGET_2 = {"system": 500, "tools": 300, "history": 200, "tool_result": 800, "current_input": 100}
+
+EVENTS = [
+    {"type": "run_start", "input": "分析影响面", "name": "hy-impact"},
+    {
+        "type": "llm_call",
+        "round": 1,
+        "ok": True,
+        "model": "test-model",
+        "latency_ms": 1200,
+        "prompt_tokens": 1000,
+        "completion_tokens": 50,
+        "messages": 3,
+        "tools": 10,
```

### 二、静态候选：依赖方（逐个判断：导入失败？行为变？描述过期？）

- `tests/integration/test_llm_e2e.py`
  ```text
    6: import pytest
    8: from hy_agent import LLM, SimpleAgent
    9: from hy_agent.config.llm_settings import LLMSettings
  ```

- `tests/integration/test_mcp_e2e.py`
  ```text
    6: import importlib.util
    7: import sys
    8: from pathlib import Path
    10: import pytest
  ```

- `tests/unit/test_impact.py`
  ```text
    2: import json
    4: from evals.metrics import aggregate, evaluate_task, normalize_paths, prf
    5: from hy_agent.cli import main
    6: from hy_agent.tasks.impact import parse_agent_report, static_impact
  ```

- `tests/unit/test_tool_loop.py`
  ```text
    2: from hy_agent import Context, SimpleAgent
  ```

- `src/hy_agent/tasks/impact.py`
  ```text
    10: from __future__ import annotations
    12: import json
    13: import re
    14: from dataclasses import dataclass, field
  ```

### 三、静态候选：测试（跑它能发现这次改动的错误吗）

- `tests/unit/test_runtime.py` ← **它本身就在 diff 里**（规范 §4：改了测试就得跑它，静态引擎不会把它列进候选）
  - test_completed_returns_result_and_writes_history
  - test_tool_result_is_backfilled_and_usage_accumulated
  - test_max_rounds_is_reported
  - test_converge_nudge_is_injected_before_last_round
  - test_llm_error_after_retries_keeps_user_input
  - test_tool_failures_stop_and_report
  - test_policy_denial_is_recorded_not_raised
  - test_tool_timeout_is_reported

- `tests/unit/test_trace.py` ← **它本身就在 diff 里**（规范 §4：改了测试就得跑它，静态引擎不会把它列进候选）
  - test_summarize_counts_tokens_and_tools
  - test_summarize_reports_stop_reason_and_latency
  - test_budget_average_finds_biggest_bucket
  - test_cost_is_opt_in
  - test_markdown_has_all_sections
  - test_empty_trace_does_not_crash
  - test_timeline_shows_what_model_said_and_called
  - test_transcript_keeps_every_message

- `tests/integration/test_llm_e2e.py`
  - test_chat_connectivity
  - test_agent_calls_local_tool
  - test_agent_keeps_history_across_turns

- `tests/integration/test_mcp_e2e.py`
  - test_client_lists_and_calls_remote_tool
  - test_component_exposes_prefixed_tools
  - test_agent_uses_mcp_tool

- `tests/unit/test_impact.py`
  - test_static_impact_finds_dependents_and_tests
  - test_static_impact_flags_missing_tests
  - test_report_markdown_has_sections
  - test_parse_agent_report_reads_json_block
  - test_parse_agent_report_degrades_without_json
  - test_parse_agent_report_accepts_bare_json
  - test_prf_basic
  - test_normalize_paths_dedupes

- `tests/unit/test_runtime.py`
  - test_completed_returns_result_and_writes_history
  - test_tool_result_is_backfilled_and_usage_accumulated
  - test_max_rounds_is_reported
  - test_converge_nudge_is_injected_before_last_round
  - test_llm_error_after_retries_keeps_user_input
  - test_tool_failures_stop_and_report
  - test_policy_denial_is_recorded_not_raised
  - test_tool_timeout_is_reported

- `tests/unit/test_tool_loop.py`
  - test_tool_loop_executes_tool_and_returns
  - test_tool_loop_gives_up_after_consecutive_failures
  - test_tool_loop_stops_at_max_rounds
  - test_llm_failure_returns_fallback
  - test_history_is_accumulated_across_turns
  - test_close_tears_down_providers

- `tests/unit/test_trace.py`
  - test_summarize_counts_tokens_and_tools
  - test_summarize_reports_stop_reason_and_latency
  - test_budget_average_finds_biggest_bucket
  - test_cost_is_opt_in
  - test_markdown_has_all_sections
  - test_empty_trace_does_not_crash
  - test_timeline_shows_what_model_said_and_called
  - test_transcript_keeps_every_message

### 四、我的判定（一行一个路径，空格分隔；没有就留空）

affected:

tests:

## 3. e7c4d7a feat: 增强SimpleAgent工具调用能力和历史记录管理

- 区间：`e7c4d7a~1..e7c4d7a`
- 直接改过 5 个文件 · 依赖方候选 2 个 · 测试候选 0 个（另有 1 个测试文件就在 diff 里）

### 一、diff 里直接改过的文件（按规范：无条件算 affected）

#### `src/hy_agent/agents/simlpe_agent.py`

```diff
--- a/src/hy_agent/agents/simlpe_agent.py
+++ b/src/hy_agent/agents/simlpe_agent.py
@@ -3,6 +3,8 @@ from ..core.llm import LLM
+from ..core.message import Message
+import re
@@ -20,7 +22,7 @@ class SimpleAgent(Agent):
-    async def run(self, input_text: str, stream: bool = False, **kwargs) -> str:
+    async def run(self, input_text: str, stream: bool = False, tool_retries: int = 3, **kwargs) -> str:
@@ -28,10 +30,181 @@ class SimpleAgent(Agent):
-        messages = [
-            {"role": "system", "content": self.system_prompt},
-            {"role": "user", "content": input_text}
-        ]
+        messages = []
+
+        # 获取系统提示词，系统提示词应该是agent的系统提示词，包含工具信息
+        enhanced_system_prompt = self.get_enhanced_system_prompt()
+        messages.append({"role": "system", "content": enhanced_system_prompt})
+
+        #根据历史交流添加信息
+        if self._history:
+            for mes in self._history:
+                messages.append({"role": mes.role, "content": mes.content})
+
```

#### `src/hy_agent/tools/__init__.py`

```diff
--- a/src/hy_agent/tools/__init__.py
+++ b/src/hy_agent/tools/__init__.py
@@ -0,0 +1,15 @@
+"""Tools module for hy-agent"""
+from .base import Tool
+from .chain import ToolChain
+from .registry import ToolRegistry, get_default_registry, register_tool, get_tool
+from .async_excutor import AsyncToolExecutor
+
+__all__ = [
+    "Tool",
+    "ToolChain",
+    "ToolRegistry",
+    "AsyncToolExecutor",
+    "get_default_registry",
+    "register_tool",
+    "get_tool",
+]
```

#### `src/hy_agent/tools/builtin/__init__.py`

```diff
--- /dev/null
+++ b/src/hy_agent/tools/builtin/__init__.py
@@ -0,0 +1,8 @@
+"""Built-in tools for hy-agent"""
+from .calcutor import CalculatorTool
+from .search import BaiduSearchTool
+
+__all__ = [
+    "CalculatorTool",
+    "BaiduSearchTool",
+]
```

#### `src/hy_agent/tools/registry.py`

```diff
--- a/src/hy_agent/tools/registry.py
+++ b/src/hy_agent/tools/registry.py
@@ -1,6 +1,8 @@
-from typing import Dict, Optional, List
+from typing import Dict, Optional, List, Any
+import json
+import re
@@ -13,6 +15,10 @@ class ToolRegistry:
+    def register_tool(self, tool: Tool) -> None:
+        """Register a tool (alias for register)"""
+        self.register(tool)
+
@@ -32,6 +38,80 @@ class ToolRegistry:
+    def get_tool_descriptions(self) -> str:
+        """Get formatted descriptions of all registered tools for system prompt"""
+        if not self._tools:
+            return "暂无可用工具"
+
+        descriptions = []
+        for tool in self._tools.values():
+            desc_parts = [f"**{tool.name}**: {tool.description}"]
+
+            if tool.parameters:
+                params_str = []
```

#### `test_simple_agent.py`

```diff
--- /dev/null
+++ b/test_simple_agent.py
@@ -0,0 +1,77 @@
+import asyncio
+from src.hy_agent.core.llm import LLM
+from src.hy_agent.tools.registry import ToolRegistry
+from src.hy_agent.tools.builtin.calcutor import CalculatorTool
+from src.hy_agent.agents.simlpe_agent import SimpleAgent
+
+
+async def test_simple_agent_no_tools():
+    """测试SimpleAgent无工具调用"""
+    print("===== 测试 SimpleAgent 无工具调用 =====")
+    llm = LLM()
+    agent = SimpleAgent(
+        name="test_agent",
+        llm=llm,
+        system_prompt="你是一个简洁回答助手，简短回复",
+        enable_tool_calling=False
+    )
+    result = await agent.run("简单介绍Python异步async/await")
+    print(f"\n【结果】\n{result}\n")
+
+
```

### 二、静态候选：依赖方（逐个判断：导入失败？行为变？描述过期？）

- `src/hy_agent/tools/builtin/calcutor.py`
  ```text
    2: from typing import Any
    3: from ..base import Tool
    25: import math
  ```

- `src/hy_agent/tools/builtin/search.py`
  ```text
    2: import json
    3: import urllib.request
    4: import urllib.parse
    5: from typing import Any, Dict, List
  ```

### 三、静态候选：测试（跑它能发现这次改动的错误吗）

- `test_simple_agent.py` ← **它本身就在 diff 里**（规范 §4：改了测试就得跑它，静态引擎不会把它列进候选）
  （没解析到 test_ 开头的用例）

### 四、我的判定（一行一个路径，空格分隔；没有就留空）

affected:

tests:

