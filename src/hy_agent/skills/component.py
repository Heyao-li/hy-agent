"""SkillComponent - 把技能系统适配为通用 Component

任何 agent 只要在 ContextManager 里装配本组件，
即可获得"技能索引注入 + load_skill 三件套工具"。
组件内部持有 per-agent 的 SkillSession，多 agent 隔离。
"""
from typing import List

from ..context.providers import Provider
from ..tools.base import Tool
from .manager import SkillManager
from .session import SkillSession
from .system_tools import create_skill_tools


class SkillComponent(Provider):
    """技能系统组件：注入技能索引 + 提供技能三件套工具"""

    def __init__(self, manager: SkillManager):
        self.session = SkillSession(manager)
        self.tools: List[Tool] = create_skill_tools(self.session)

    # ---------------- Component 协议 ----------------

    def provide_system_prompt(self) -> str:
        return ""

    def provide_context(self) -> str:
        parts = []

        index = self.session.manager.describe_for_prompt()
        if index:
            parts.append(index)

        active_context = self.session.build_active_context()
        if active_context:
            parts.append(f"## 当前已激活技能（必须严格遵循这些执行手册）:\n{active_context}")

        return "\n\n".join(parts)

    def provide_tools(self) -> List[Tool]:
        return self.tools

    # ---------------- 会话管理便利方法 ----------------

    def list_skills(self) -> List[str]:
        return self.session.manager.list_names()

    def clear_active(self) -> None:
        self.session.clear()