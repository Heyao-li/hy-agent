# affected 初稿（机械事实 + 待你确认）

> 生成自 `evals/draft_affected.py` · 7 条任务 · 判定口径见 `docs/annotation.md`

怎么用：每条只需两件事——**删掉不认同的候选**、**补上机械规则看不见的**（见每节末尾）。

## 1. c2b2e90 工具兼容 openai schema 格式

- 区间：`c2b2e90~1..c2b2e90`
- 实测挂掉的测试：（无）

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `src/hy_agent/agents/simlpe_agent.py` | diff 直接改动 |
| `src/hy_agent/core/llm.py` | diff 直接改动 |
| `src/hy_agent/tools/base.py` | diff 直接改动 |
| `src/hy_agent/tools/chain.py` | diff 直接改动 |
| `src/hy_agent/tools/registry.py` | diff 直接改动 |
| （无额外文件） | 实测没有暴露出「未改动但受影响」的源文件 |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = []

### 我的判定（删/补之后把 affected 填这里）

affected:

## 2. 2f7fa1e feat: 补标注规范与交互式标注器，并为 run_tests 工具补真实执行测试

- 区间：`2f7fa1e~1..2f7fa1e`
- 实测挂掉的测试：`tests/unit/test_annotate.py`

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `README.md` | 文档 |
| `chapters/README.md` | 文档 |
| `docs/annotation.md` | 文档 |
| `docs/results/impact-v0.1.md` | 文档 |
| `evals/annotate.py` | diff 直接改动 |
| `tests/unit/test_annotate.py` | diff 直接改动 |
| `tests/unit/test_readonly_tools.py` | diff 直接改动 |
| （无额外文件） | 实测没有暴露出「未改动但受影响」的源文件 |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = ["tests/unit/test_annotate.py", "tests/unit/test_readonly_tools.py"]

### 我的判定（删/补之后把 affected 填这里）

affected:

## 3. ac4351d feat: 补齐运行时可观测字段并新增 hy trace 聚合报表（成本/延迟/工具质量/上下文归因）

- 区间：`ac4351d~1..ac4351d`
- 实测挂掉的测试：`tests/unit/test_runtime.py`, `tests/unit/test_trace.py`

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `.gitignore` | diff 直接改动 |
| `README.md` | 文档 |
| `chapters/README.md` | 文档 |
| `src/hy_agent/cli.py` | diff 直接改动 |
| `src/hy_agent/core/runtime.py` | diff 直接改动 |
| `src/hy_agent/trace.py` | diff 直接改动 |
| `tests/unit/test_runtime.py` | diff 直接改动 |
| `tests/unit/test_trace.py` | diff 直接改动 |
| `src/hy_agent/context/__init__.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |
| `src/hy_agent/security/policy.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |
| `src/hy_agent/tools/base.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = ["tests/unit/test_runtime.py", "tests/unit/test_trace.py"]

### 我的判定（删/补之后把 affected 填这里）

affected:

## 4. e7c4d7a feat: 增强SimpleAgent工具调用能力和历史记录管理

- 区间：`e7c4d7a~1..e7c4d7a`
- 实测挂掉的测试：`test_simple_agent.py`

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `src/hy_agent/agents/simlpe_agent.py` | diff 直接改动 |
| `src/hy_agent/tools/__init__.py` | diff 直接改动 |
| `src/hy_agent/tools/builtin/__init__.py` | diff 直接改动 |
| `src/hy_agent/tools/registry.py` | diff 直接改动 |
| `test_simple_agent.py` | diff 直接改动 |
| （无额外文件） | 实测没有暴露出「未改动但受影响」的源文件 |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = ["test_simple_agent.py"]

### 我的判定（删/补之后把 affected 填这里）

affected:

## 5. c289d49 fix: 按首次真实 agent 运行的结果补 trace 诊断字段、修正轮次计数与变更文件缺失，并扩充评测任务生成

- 区间：`c289d49~1..c289d49`
- 实测挂掉的测试：`tests/unit/test_impact.py`, `tests/unit/test_runtime.py`

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `docs/results/impact-v0.1.md` | 文档 |
| `evals/gen_tasks.py` | diff 直接改动 |
| `evals/impact/tasks.json` | diff 直接改动 |
| `evals/metrics.py` | diff 直接改动 |
| `evals/run.py` | diff 直接改动 |
| `src/hy_agent/core/runtime.py` | diff 直接改动 |
| `src/hy_agent/tasks/impact.py` | diff 直接改动 |
| `tests/integration/test_llm_e2e.py` | diff 直接改动 |
| `tests/unit/test_impact.py` | diff 直接改动 |
| `tests/unit/test_runtime.py` | diff 直接改动 |
| `src/hy_agent/cli.py` | 被失败测试覆盖：`tests/unit/test_impact.py` |
| `src/hy_agent/context/__init__.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |
| `src/hy_agent/security/policy.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |
| `src/hy_agent/tools/base.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |
| `src/hy_agent/trace.py` | 被失败测试覆盖：`tests/unit/test_runtime.py` |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = ["tests/unit/test_impact.py", "tests/unit/test_runtime.py", "tests/integration/test_llm_e2e.py"]

### 我的判定（删/补之后把 affected 填这里）

affected:

## 6. e7711c2 fix: 补齐打包安装与配置惰性加载，修复 DCP 异步崩溃并将测试迁移到 pytest

- 区间：`e7711c2~1..e7711c2`
- 实测挂掉的测试：`tests/unit/test_config_lazy.py`, `tests/unit/test_context.py`

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `.env.example` | diff 直接改动 |
| `.gitignore` | diff 直接改动 |
| `README.md` | 文档 |
| `pyproject.toml` | diff 直接改动 |
| `src/hy_agent/config/__init__.py` | diff 直接改动 |
| `src/hy_agent/config/llm_settings.py` | diff 直接改动 |
| `src/hy_agent/config/log_settings.py` | diff 直接改动 |
| `src/hy_agent/context/context.py` | diff 直接改动 |
| `src/hy_agent/core/agent.py` | diff 直接改动 |
| `src/hy_agent/core/llm.py` | diff 直接改动 |
| `src/hy_agent/core/logger.py` | diff 直接改动 |
| `src/hy_agent/py.typed` | diff 直接改动 |
| `tests/conftest.py` | diff 直接改动 |
| `tests/e2e_test.py` | diff 直接改动 |
| `tests/integration/test_llm_e2e.py` | diff 直接改动 |
| `tests/integration/test_mcp_e2e.py` | diff 直接改动 |
| `tests/unit/test_config_lazy.py` | diff 直接改动 |
| `tests/unit/test_context.py` | diff 直接改动 |
| `tests/unit/test_skills.py` | diff 直接改动 |
| `tests/unit/test_tool_loop.py` | diff 直接改动 |
| `tests/unit/test_tools.py` | diff 直接改动 |
| `uv.lock` | diff 直接改动 |
| `src/hy_agent/context/__init__.py` | 被失败测试覆盖：`tests/unit/test_context.py` |
| `src/hy_agent/tools/builtin/calcutor.py` | 被失败测试覆盖：`tests/unit/test_context.py` |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = ["tests/unit/test_config_lazy.py", "tests/unit/test_context.py", "tests/e2e_test.py", "tests/integration/test_llm_e2e.py", "tests/integration/test_mcp_e2e.py", "tests/unit/test_skills.py", "tests/unit/test_tool_loop.py", "tests/unit/test_tools.py"]

### 我的判定（删/补之后把 affected 填这里）

affected:

## 7. 7519ed2 清楚旧的冗余的代码

- 区间：`7519ed2~1..7519ed2`
- 实测挂掉的测试：（无）

### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）

| 文件 | 依据 |
|---|---|
| `src/_init__.py` | diff 直接改动 |
| `src/hy_agent/context/__init__.py` | diff 直接改动 |
| `src/hy_agent/context/context.py` | diff 直接改动 |
| `src/hy_agent/context/providers.py` | diff 直接改动 |
| `src/hy_agent/core/__init__.py` | diff 直接改动 |
| `src/hy_agent/core/agent.py` | diff 直接改动 |
| `src/hy_agent/core/component.py` | diff 直接改动 |
| `src/hy_agent/core/context.py` | diff 直接改动 |
| `src/hy_agent/mcp/component.py` | diff 直接改动 |
| `src/hy_agent/skills/component.py` | diff 直接改动 |
| `src/hy_agent/tools/__init__.py` | diff 直接改动 |
| `src/hy_agent/tools/async_excutor.py` | diff 直接改动 |
| `src/hy_agent/tools/chain.py` | diff 直接改动 |
| `src/hy_agent/tools/registry.py` | diff 直接改动 |
| `tests/e2e_mcp_server.py` | diff 直接改动 |
| `tests/e2e_test.py` | diff 直接改动 |
| `uv.lock` | diff 直接改动 |
| （无额外文件） | 实测没有暴露出「未改动但受影响」的源文件 |

### 你要补的两类（机械规则看不见）

1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；
2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。

### 现状：tests（实测） = ["tests/e2e_test.py"]

### 我的判定（删/补之后把 affected 填这里）

affected:

