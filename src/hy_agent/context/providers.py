"""Provider 协议：一切可插拔能力单元的统一接口

Tool / Skill / MCP / 提示词都实现 Provider，无差别装配进 Context，
由 Context 统一管理并注入单次大模型调用。
"""
from abc import ABC
from typing import List, Union

from ..tools.base import Tool


class Provider(ABC):
    """可插拔能力单元（所有钩子默认空实现，按需覆盖）"""

    async def prepare(self) -> None:
        """运行期初始化（惰性建连/拉取 schema），须保持幂等"""
        pass

    async def teardown(self) -> None:
        """收尾清理（释放连接/会话态）"""
        pass

    def provide_system_prompt(self) -> str:
        """作为 system prompt 一部分的角色/约束提示词（无则返回 ""）"""
        return ""

    def provide_context(self) -> str:
        """注入上下文的文本（skill 索引/MCP 资源清单等，无则返回 ""）"""
        return ""

    def provide_tools(self) -> List[Tool]:
        """贡献的工具列表（无则返回 []）"""
        return []


class PromptProvider(Provider):
    """提示词提供者：一段 system prompt 文本"""

    def __init__(self, prompt: str = ""):
        self.prompt = prompt

    def provide_system_prompt(self) -> str:
        return self.prompt


class ToolProvider(Provider):
    """工具提供者：把任意工具包装为可插拔单元"""

    def __init__(self, tools: Union[Tool, List[Tool]]):
        if isinstance(tools, Tool):
            tools = [tools]
        self.tools: List[Tool] = list(tools)

    def provide_tools(self) -> List[Tool]:
        return self.tools


# 兼容旧名（从 core.component 迁移而来）
Component = Provider
SystemPromptComponent = PromptProvider
ToolComponent = ToolProvider