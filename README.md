# hy-agent

模块化、可插拔的 Agent 框架。核心思路只有一句话：

> **一切能力（工具 / 技能 / MCP / 提示词）都是 Provider，统一装配进 Context，由 Context 组装单次大模型调用。**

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
Agent.run() ──► run_tool_loop()              # 通用工具循环（core/agent.py）
   │                │
   │                ├─ Context.prepare_all()  # 惰性建连：MCP / 技能扫描
   │                ├─ Context.build_call()   # 组装 messages + tools（async）
   │                └─ LLM.chat() ──► 工具调用 ──► ToolRegistry.execute_tool()
   ▼
Context ──┬─ History        对话历史（可裁剪）
          ├─ DCP            上下文压缩（当前为占位实现）
          └─ Providers ──┬─ PromptProvider   system prompt 片段
                         ├─ ToolProvider     本地工具
                         ├─ SkillComponent   技能索引 + load_skill/load_reference/run_skill_script
                         └─ MCPComponent     远端工具 + 资源/提示词清单
```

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
├── core/         Agent 基类（含工具循环）、LLM 客户端、Message、日志
├── context/      Context 枢纽、Provider 协议、History、DCP
├── tools/        Tool 基类、ToolRegistry、builtin 工具
├── skills/       技能扫描/索引/懒加载/脚本执行（SkillManager + SkillSession）
├── mcp/          MCP 连接池（stdio/sse）、工具适配、资源读取
├── agents/       具体 Agent 实现（SimpleAgent）
└── config/       惰性配置（LLM / 日志）
skills/           技能目录：<name>/skill.md + references/ + scripts/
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

## 已知限制与路线图

- [ ] `DCP` 上下文压缩仍为占位实现（接口已 async 化，`dcp.enabled=True` 不会再崩）
- [ ] MCP 连接在"建连任务"与"关闭任务"不同时会触发 anyio cancel scope 异常，需改为常驻 worker 任务
- [ ] 工具 schema 在 `Tool.to_openai_schema()` 与 MCP adapter 之间存在一次有损转换（嵌套 object/array 会丢信息）
- [ ] 不支持流式输出
- [ ] 没有 CLI 入口，示例目前散落在 `tests/`
- [ ] `CalculatorTool` 使用 `eval`，仅适合可信场景
