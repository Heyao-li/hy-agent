"""SkillSession - 每 agent 一份的会话态技能状态

SkillManager 只读可共享；"哪些技能已激活"是会话态，
必须 per-agent 隔离，避免多 agent 共享 manager 时互相污染。
"""
from typing import List, Optional, Set

from ..core.logger import get_logger
from .manager import SkillManager, SkillNotFoundError
from .model import Skill, SkillBundle

logger = get_logger(__name__)


class SkillSession:
    """绑定一个 SkillManager 的会话态技能上下文"""

    def __init__(self, manager: SkillManager):
        self.manager = manager
        self._active: Set[str] = set()

    # ---------------- 激活状态 ----------------

    def is_active(self, name: str) -> bool:
        return name in self._active

    def active_names(self) -> List[str]:
        return sorted(self._active)

    def active_skills(self) -> List[Skill]:
        return [self.manager.get(n) for n in self.active_names() if self.manager.get(n)]

    def load(self, name: str) -> SkillBundle:
        """加载技能并标记为激活（本会话内）"""
        bundle = self.manager.load(name)
        self._active.add(name)
        logger.info(f"技能 '{name}' 已加载并激活(会话内)")
        return bundle

    def clear(self) -> None:
        """清除本会话全部激活技能"""
        self._active.clear()

    def build_active_context(self) -> str:
        """汇总已激活技能的正文，用于跨轮次保持技能指导可见"""
        parts = []
        for skill in self.active_skills():
            if skill.body:
                parts.append(f"### 技能[{skill.name}] 执行手册:\n{skill.body}")
        return "\n\n".join(parts)

    # ---------------- 转发只读能力 ----------------

    def read_reference(self, name: str, file_name: str) -> str:
        return self.manager.read_reference(name, file_name)

    async def run_script(
        self,
        name: str,
        file_name: str | None = None,
        args: Optional[dict] = None,
        timeout: Optional[int] = None,
    ) -> dict:
        return await self.manager.run_script(name, file_name, args=args, timeout=timeout)