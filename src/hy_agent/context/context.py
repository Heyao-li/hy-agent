"""Context - agent 上下文的唯一枢纽（独立模块）

统一管理：
- tool（工具）
- mcp（MCP server）
- skill（技能）
- 提示词（system prompt）
- 历史信息（history）
- dcp（上下文压缩，占位）

所有能力以 Provider 形式可插拔装配，最终由 build_call() 组装成
单次大模型调用的完整载荷（messages + tools）。
"""
from typing import Any, Dict, List, Optional, Union

from ..core.logger import get_logger
from ..core.message import Message, MessageRole
from ..tools.base import Tool
from .dcp import DCP
from .history import History
from .providers import PromptProvider, Provider, ToolProvider

logger = get_logger(__name__)


class LLMCall:
    """一次大模型调用的完整载荷"""

    def __init__(self, messages: List[Dict], tools: Optional[List[Dict]] = None):
        self.messages = messages
        self.tools = tools

    def __repr__(self) -> str:
        return f"LLMCall(messages={len(self.messages)}, tools={len(self.tools or [])})"


class Context:
    """统一管理全部可插拔能力，并组装单次大模型调用

    支持两种装配方式：
    1. 声明式（推荐）：构造参数直接声明 tool/mcp/skill/提示词
    2. 插拔式：add_provider() / add_tools() / add_skills() / add_mcp() 随时追加
    """

    def __init__(
        self,
        components: Optional[List[Provider]] = None,
        *,
        system_prompt: Union[str, List[str]] = "",
        tools: Union[Tool, List[Tool], Provider, List[Provider], None] = None,
        skills=None,            # SkillManager | str(目录) | SkillComponent
        mcp=None,               # MCPManager | MCPServerConfig | list[MCPServerConfig] | MCPComponent
        providers: Union[Provider, List[Provider], None] = None,
        history: Optional[History] = None,
        dcp: Optional[DCP] = None,
    ):
        self._providers: List[Provider] = []
        self.history = history or History()
        self.dcp = dcp or DCP()
        self._tool_schemas_cache: Optional[List[Dict]] = None
        self._tools_registry_cache = None

        # 兼容旧用法：ContextManager([组件...]) 位置参数
        for comp in components or []:
            self.add_provider(comp)

        # 声明式装配
        if system_prompt:
            for prompt in ([system_prompt] if isinstance(system_prompt, str) else system_prompt):
                self.add_provider(PromptProvider(prompt))
        if tools is not None:
            self.add_tools(tools)
        if skills is not None:
            self.add_skills(skills)
        if mcp is not None:
            self.add_mcp(mcp)
        for p in (providers if isinstance(providers, list) else [providers]) or []:
            if p is not None:
                self.add_provider(p)

    # ================= 装配（可插拔） =================

    def add_provider(self, provider: Provider) -> None:
        """装配任意可插拔能力单元"""
        self._providers.append(provider)
        self._invalidate_tool_cache()

    def add_component(self, provider: Provider) -> None:
        """add_provider 的兼容别名"""
        self.add_provider(provider)

    def add_system_prompt(self, prompt: Union[str, List[str]]) -> None:
        """快捷地追加提示词"""
        for p in ([prompt] if isinstance(prompt, str) else prompt):
            self.add_provider(PromptProvider(p))

    def add_tools(self, tools: Union[Tool, List[Tool], Provider, List[Provider]]) -> None:
        """装配工具；可传 Tool / Provider / 它们的列表"""
        if isinstance(tools, Tool):
            self.add_provider(ToolProvider([tools]))
        elif isinstance(tools, Provider):
            self.add_provider(tools)
        else:
            for t in tools:
                if isinstance(t, Tool):
                    self.add_provider(ToolProvider([t]))
                elif isinstance(t, Provider):
                    self.add_provider(t)

    def add_skills(self, skills) -> None:
        """装配技能：接受 SkillManager | 技能目录 str | SkillComponent"""
        from ..skills.component import SkillComponent
        from ..skills.manager import SkillManager

        if isinstance(skills, SkillComponent):
            self.add_provider(skills)
        else:
            if not isinstance(skills, SkillManager):
                skills = SkillManager(skills)
            self.add_provider(SkillComponent(skills))

    def add_mcp(self, mcp) -> None:
        """装配 MCP：接受 MCPManager | MCPServerConfig | list[MCPServerConfig] | MCPComponent"""
        from ..mcp.component import MCPComponent
        from ..mcp.config import MCPServerConfig
        from ..mcp.manager import MCPManager

        if isinstance(mcp, MCPComponent):
            self.add_provider(mcp)
        else:
            if isinstance(mcp, MCPServerConfig):
                mcp = [mcp]
            if not isinstance(mcp, MCPManager):
                mcp = MCPManager(list(mcp))
            self.add_provider(MCPComponent(mcp))

    def remove_provider(self, provider: Provider) -> bool:
        try:
            self._providers.remove(provider)
            self._invalidate_tool_cache()
            return True
        except ValueError:
            return False

    def get_providers(self) -> List[Provider]:
        return list(self._providers)

    def get_components(self) -> List[Provider]:
        return self.get_providers()

    def _invalidate_tool_cache(self) -> None:
        self._tool_schemas_cache = None
        self._tools_registry_cache = None

    # ================= 生命周期 =================

    async def prepare_all(self) -> None:
        """触发全部 provider 初始化（幂等）"""
        for comp in self._providers:
            try:
                await comp.prepare()
            except Exception as e:
                logger.error(f"Provider {type(comp).__name__} prepare 失败: {e}")
        self._invalidate_tool_cache()

    async def close(self) -> None:
        """触发全部 provider teardown"""
        for comp in reversed(self._providers):
            try:
                await comp.teardown()
            except Exception:
                pass

    # ================= 上下文构建 =================

    def build_system_prompt(self) -> str:
        """聚合所有 provider 的 system prompt 片段 + 上下文文本"""
        parts: List[str] = []
        for comp in self._providers:
            for text in (comp.provide_system_prompt(), comp.provide_context()):
                if text and text not in parts:
                    parts.append(text)
        return "\n\n".join(parts)

    def build_tool_schemas(self) -> List[Dict]:
        """聚合所有 provider 的工具 schema（缓存），同名工具保留首个"""
        if self._tool_schemas_cache is not None:
            return self._tool_schemas_cache

        schemas: Dict[str, Dict] = {}
        for comp in self._providers:
            for tool in comp.provide_tools():
                if tool.name in schemas:
                    logger.warning(
                        f"检测到重复工具名 '{tool.name}'（来源 {type(comp).__name__}），"
                        "已保留首个定义。可通过 tool_prefix 等避免冲突。"
                    )
                    continue
                schemas[tool.name] = tool.to_openai_schema()
        self._tool_schemas_cache = list(schemas.values())
        return self._tool_schemas_cache

    def build_tools_registry(self):
        """聚合出可执行工具的注册表（缓存）"""
        if self._tools_registry_cache is not None:
            return self._tools_registry_cache

        from ..tools.registry import ToolRegistry
        registry = ToolRegistry()
        for comp in self._providers:
            for tool in comp.provide_tools():
                registry.register(tool)
        self._tools_registry_cache = registry
        return self._tools_registry_cache

    def build_messages(self, input_text: str) -> List[Dict]:
        """生成一次 LLM 调用的消息列表：system + history + user"""
        return self.build_call(input_text, dcp=False).messages

    def build_call(
        self,
        input_text: str,
        *,
        dcp: Optional[bool] = None,
    ) -> LLMCall:
        """组装单次大模型调用的完整载荷（messages + tools）

        Args:
            input_text: 用户输入
            dcp: 是否应用上下文压缩；None = 跟随 self.dcp.enabled
        """
        messages: List[Dict] = []

        system_prompt = self.build_system_prompt()
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        history: List[Message] = self.history.get()
        if self.dcp.enabled if dcp is None else dcp:
            import asyncio
            try:
                history = asyncio.run(self.dcp.compress(history))
            except NotImplementedError as e:
                logger.warning(f"DCP 压缩未实现，原样注入: {e}")

        messages.extend(
            {"role": m.role, "content": m.content} for m in history
        )
        messages.append({"role": "user", "content": input_text})

        return LLMCall(messages=messages, tools=self.build_tool_schemas() or None)

    # ================= 历史维护 =================

    def add_message(self, role: MessageRole, content: str) -> None:
        self.history.add(role, content)

    def get_history(self) -> List[Message]:
        return self.history.get()

    def clear_history(self) -> None:
        self.history.clear()

    def __repr__(self) -> str:
        tools = [s.get("function", {}).get("name", "?") for s in self.build_tool_schemas()]
        return f"Context(providers={len(self._providers)}, tools={tools})"