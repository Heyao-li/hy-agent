"""SimpleAgent - 声明式的具体 Agent

定义 Agent 时直接声明它使用的工具/技能/提示词/MCP/上下文压缩，
随后即可运行。所有能力统一交给 Context 管理并注入单次大模型调用。

用法（声明式）:
    agent = SimpleAgent(
        name="researcher",
        llm=llm,
        system_prompt=["你是资深行业研究员", "回答要有数据支撑"],
        tools=[搜索工具, 计算工具],
        skills=SkillManager("skills"),   # 或直接传技能目录字符串 "skills"
        mcp=[MCPServerConfig(...), ...],
    )
    result = await agent.run("帮我调研一下...")
"""
from typing import Dict, List, Optional, Union

from ..context import Context, DCP, History
from ..core.agent import Agent
from ..core.llm import LLM
from ..core.logger import get_logger
from ..skills.component import SkillComponent
from ..skills.manager import SkillManager
from ..tools.base import Tool

logger = get_logger(__name__)


class SimpleAgent(Agent):
    """最简单的 agent：能力完全由声明式参数决定，可自由插拔"""

    def __init__(
        self,
        name: str,
        llm: LLM,
        *,
        system_prompt: Union[str, List[str]] = "",
        tools: Optional[Union[Tool, List[Tool]]] = None,
        skills=None,             # SkillManager | 技能目录 str | SkillComponent
        mcp=None,                # MCPManager | MCPServerConfig | list[MCPServerConfig] | MCPComponent
        dcp: Optional[DCP] = None,
        history: Optional[History] = None,
        context: Optional[Context] = None,
        max_tool_rounds: int = 20,
    ):
        if context is None:
            context = Context(
                system_prompt=system_prompt,
                tools=tools,
                skills=skills,
                mcp=mcp,
                dcp=dcp,
                history=history,
            )
        super().__init__(name=name, llm=llm, context=context)
        self.MAX_TOOL_ROUNDS = max_tool_rounds
        logger.info(
            f"SimpleAgent(name={self.name}),初始化完成,"
            f"组件数={len(self.context.get_providers())},max_tool_rounds={max_tool_rounds}"
        )

    # ---------------- 主入口 ----------------

    async def run(self, input_text: str, tool_retries: int = 3, **kwargs) -> str:
        """统一入口，共享基类的通用工具循环"""
        return await self.run_tool_loop(input_text, tool_retries=tool_retries)

    # ---------------- 便利装配方法 ----------------

    def add_tools(self, tools) -> None:
        """快捷：动态装配一个或多个工具"""
        self.context.add_tools(tools)

    def add_tool(self, tool) -> None:
        """添加单个工具"""
        self.context.add_tools(tool)

    def add_skills(self, skills_dir: str = "skills", skill_manager: Optional[SkillManager] = None) -> SkillComponent:
        """快捷：动态装配技能系统组件"""
        manager = skill_manager or SkillManager(skills_dir)
        component = SkillComponent(manager)
        self.context.add_provider(component)
        logger.info(f"SimpleAgent(name={self.name}),已装配技能系统，技能: {component.list_skills()}")
        return component

    def add_mcp(self, mcp) -> None:
        """快捷：动态装配 MCP"""
        self.context.add_mcp(mcp)

    def add_system_prompt(self, prompt: str) -> None:
        """快捷：追加提示词组件"""
        self.context.add_system_prompt(prompt)

    # ---------------- 技能查看 ----------------

    def list_skills(self) -> list:
        """列出当前装配的技能组件中的技能"""
        for comp in self.context.get_providers():
            if isinstance(comp, SkillComponent):
                return comp.list_skills()
        return []