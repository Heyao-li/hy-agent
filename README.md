# hy-agent

**`hy` —— 一个从"读代码"长到"写代码"的 coding agent。** 边做成品，边把 agent 的机制一个个学透。

先做"读与判"：给定一次变更，说清影响面、该跑哪些测试、风险在哪；可评测之后再生出写能力。

架构上只有一句话：

> **一切能力（工具 / 技能 / MCP / 提示词）都是 Provider，统一装配进 Context，由 Context 组装单次大模型调用。**

产品定义见 [`docs/product.md`](docs/product.md)，机制索引见 [`chapters/README.md`](chapters/README.md)。

---

## 环境要求

- Python >= 3.13
- [uv](https://docs.astral.sh/uv/)

## 快速开始

```bash
git clone <repo> && cd hy-agent
uv sync                       # 创建 .venv 并以 editable 方式安装本包
cp .env.example .env          # 填入 LLM_API_KEY / LLM_MODEL_NAME / LLM_BASE_URL
```

```python
import asyncio

from hy_agent import LLM, SimpleAgent
from hy_agent.tools.builtin.calcutor import CalculatorTool

async def main():
    agent = SimpleAgent(
        name="assistant",
        llm=LLM(),                              # 从 .env 读取配置
        system_prompt=["你是严谨的助手", "能用工具就用工具"],
        tools=[CalculatorTool()],
    )
    print(await agent.run("计算 15 * 3 + 20"))

asyncio.run(main())
```

想要技能或 MCP，只需往 `SimpleAgent(...)` 里多传一个参数：

```python
agent = SimpleAgent(
    name="researcher",
    llm=LLM(),
    skills="skills",                            # 技能目录，自动注入索引 + 三件套工具
    mcp=[MCPServerConfig(name="fs", transport="stdio",
                         command="npx", args=["-y", "@modelcontextprotocol/server-filesystem", "."])],
)
```

## 用它：`hy impact`

v0.1 只做一件事：**给定一次变更，说清影响面、该跑哪些测试、风险在哪**（只读，不改任何文件）。

```bash
uv run hy impact --base HEAD~1              # 纯静态基线，零模型调用
uv run hy impact --base HEAD~1 --engine agent    # 只读 agent 自己查
uv run hy impact --base main..HEAD --json        # 机器可读
```

`--engine` 三档是刻意的对照：`static`（AST 反向依赖）是基线，`agent`（工具调用）是候选，
`hybrid`（静态打底）是折中。评测跑同一批历史 commit，看差异是否大于噪声。

agent 手里的工具全部只读，且都过一层权限策略：

| 工具 | 用途 |
| --- | --- |
| `read_file` / `list_dir` / `grep` | 读代码、建立布局、跨文件定位 |
| `git_diff` / `git_log` / `git_show` / `git_blame` | 看变更、看历史决策 |
| `py_index` | 反向依赖、符号查找、建议测试（静态索引包成工具） |
| `run_tests` | pytest，可 `collect_only` 验证测试真实存在 |
| `bash` | 逃生舱：白名单命令 + 禁止重定向/管道/串联 |

评测：`uv run python evals/run.py --engine static`，任务集在 `evals/impact/tasks.json`。

标注流程（**labels 必须人工定，不能交给模型**）：

```bash
uv run python evals/gen_tasks.py --count 10        # 从历史 commit 生成候选
uv run python evals/annotate.py                    # 逐条 y/n，写回 tasks.json
```

判定标准先读 [`docs/annotation.md`](docs/annotation.md)——没有统一规范，10 条标注彼此不可比。

### 看它跑得怎么样

```bash
uv run hy impact --base HEAD~1 --engine agent --trace traces/run.jsonl
uv run hy trace traces/run.jsonl                                # 成本 / 延迟 / 工具质量 / 上下文归因
uv run hy trace traces/run.jsonl --price-in 1 --price-out 2     # 按每百万 token 单价估算成本
```

`--trace` 写的是 jsonl 事件流（`run_start` / `llm_call` / `tool_result` / `run_end`），
`hy trace` 把它聚合成四张表：总览、停止原因分布、上下文归因（system / tools / history /
tool_result / current_input 各占多少）、工具质量（成功率、拒绝、超时、P50/P95）。

字段名对齐 OpenTelemetry GenAI 语义约定，将来接 Jaeger / Langfuse 只需加一个 exporter。
为什么现在不上 SigNoz：单用户、跑 CLI、一天几十次调用，一张表比一棵 span 树更快回答
"这次 run 贵在哪、慢在哪、败在哪"；等 v0.4 无人值守巡检再评估后端。

## 配置

所有配置都来自环境变量 / `.env`，且**惰性加载**：只 `import hy_agent` 不需要任何凭据，
缺少配置只会在真正创建 `LLM()` 时报错。

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `LLM_API_KEY` | 接口密钥（必填） | - |
| `LLM_MODEL_NAME` | 模型名（必填） | - |
| `LLM_BASE_URL` | OpenAI 兼容服务地址（必填） | - |
| `LLM_TIMEOUT` | 单次请求超时（秒） | `60` |
| `LOG_LEVEL` | 日志级别 | `INFO` |
| `LOG_SAVE_FILE` | 是否写文件日志 | `true` |
| `LOG_PATH` | 日志目录 | `./logs` |
| `LOG_MAX_SIZE` | 单文件滚动大小（字节） | `10485760` |
| `LOG_BACKUP_COUNT` | 保留的历史文件数 | `5` |

## 架构

```
用户输入
   │
   ▼
cli / SimpleAgent
   │
   ▼
AgentRuntime.run()                            # 运行时：core/runtime.py
   │      ├─ Context.prepare_all()            # 惰性建连：MCP / 技能扫描
   │      ├─ Context.build_call()             # 组装 messages + tools（async）
   │      ├─ Policy.check()                   # 工具执行前：只读策略
   │      └─ LLM.chat() ──► 工具调用 ──► ToolRegistry.execute_tool()
   │                                        （超时 / 截断 / 报错回填 / StopReason）
   ▼
Context ──┬─ History        对话历史（可裁剪）
          ├─ DCP            上下文压缩（当前为占位实现）
          └─ Providers ──┬─ PromptProvider   system prompt 片段
                         ├─ ToolProvider     本地工具
                         ├─ SkillComponent   技能索引 + load_skill/load_reference/run_skill_script
                         └─ MCPComponent     远端工具 + 资源/提示词清单
```

`AgentRuntime` 与旧 `Agent.run_tool_loop` 的区别，全在"可观测"上：停止原因（`StopReason`）、
每步记录（`StepRecord`：工具/耗时/字符数/错误类型）、单工具超时、结果截断、权限拒绝回填。
这些正是评测"失败类型分布"的前提。

Provider 协议只有四个钩子，实现它即可接入新能力：

```python
class Provider(ABC):
    async def prepare(self) -> None: ...        # 初始化（幂等）
    async def teardown(self) -> None: ...       # 释放连接
    def provide_system_prompt(self) -> str: ... # 角色/约束
    def provide_context(self) -> str: ...       # 注入上下文的清单类文本
    def provide_tools(self) -> list[Tool]: ...  # 贡献工具
```

### 目录结构

```
src/hy_agent/
├── core/         Agent 基类、AgentRuntime（工具循环）、LLM 客户端、Message、日志
├── context/      Context 枢纽、Provider 协议、History、DCP、token 预算归因
├── tools/        Tool 基类、ToolRegistry、builtin（readonly / git_tools / bash）
├── repo/         git 只读访问、Python 静态索引、工作区路径约束
├── tasks/        业务回路（v0.1：impact 影响分析）
├── security/     工具权限策略（v0.1：只读）
├── skills/       技能扫描/索引/懒加载/脚本执行（SkillManager + SkillSession）
├── mcp/          MCP 连接池（stdio/sse）、工具适配、资源读取
├── agents/       具体 Agent 实现（SimpleAgent）
├── cli.py        `hy` 命令行入口（impact / trace）
├── trace.py      jsonl 事件流聚合：成本 / 延迟 / 工具质量 / 上下文归因
└── config/       惰性配置（LLM / 日志）
skills/           技能目录：<name>/skill.md + references/ + scripts/
chapters/         机制索引：每个机制"失败案例 / 实验指标 / 现有差距"
evals/            评测：任务集 + 指标 + 跑分脚本
tests/            pytest 用例（unit / integration）
```

## 技能系统

一个技能就是一个目录：

```
skills/research/
├── skill.md                       # frontmatter(name/description/timeout) + 执行手册
├── references/methodology.md      # 按需读取的参考资料
└── scripts/rank.py                # 按需执行的脚本
```

启动时只扫描 `name + description` 生成索引注入系统提示词；模型判断需要时调用
`load_skill` 加载正文，再用 `load_reference` / `run_skill_script` 取材料，避免一次性塞满上下文。

## 测试

```bash
uv run pytest                      # 单元测试（无需凭据，不会创建 logs/）
uv run pytest -m integration       # 需要真实 LLM 的端到端用例
```

标记为 `integration` 的用例只有在配置了 `LLM_API_KEY` / `LLM_MODEL_NAME` / `LLM_BASE_URL`
时才会执行，否则显式 skip。

## 产品与路线

本仓库的目标是做出一个**能用的 coding agent `hy`**，并在做的过程中把 agent 机制一个个学透。

- 产品定义（用户、任务、指标、v0.1 范围）：[`docs/product.md`](docs/product.md)
- 机制索引（每步该学什么、该测什么数）：[`chapters/README.md`](chapters/README.md)

路线：`v0.1 hy impact`（影响分析，只读）→ `v0.2` 大仓与压缩 → `v0.3 hy ask`（问答+引用）
→ `v0.4 hy nightly`（无人值守巡检）→ `v0.5` 写模式。

当前进度（v0.1）：运行时（`AgentRuntime`）、只读工具集、只读权限策略、token 归因、
静态影响分析、评测脚本已就绪，`uv run hy impact` 可跑通；`bash` 有白名单但还没有
"审批 / 拒绝记录进 trace 的评测"（s10 的任务）。

下一步不是加功能，而是补证据：人工标注 10 条历史 commit，跑出 static / agent / hybrid
三档的 recall–precision 对照表，写进 `docs/results/`。数字不好看就改机制，而不是加功能。


