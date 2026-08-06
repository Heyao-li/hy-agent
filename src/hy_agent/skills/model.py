"""Skill data models"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class Skill:
    """一个已注册的技能（扫描磁盘 skill.md 后生成）"""

    name: str
    path: Path                      # 技能目录，如 skills/research
    description: str = ""
    body: str = ""                  # skill.md 正文（不含 frontmatter）
    metadata: Dict[str, Any] = field(default_factory=dict)
    references: List[str] = field(default_factory=list)   # references/*.md 文件名
    scripts: List[str] = field(default_factory=list)      # scripts/*.py 文件名

    @property
    def timeout(self) -> int:
        """脚本执行默认超时（秒），可在 frontmatter 覆盖"""
        try:
            return int(self.metadata.get("timeout", 60))
        except (TypeError, ValueError):
            return 60

    @property
    def skill_md_path(self) -> Path:
        return self.path / "skill.md"

    def __str__(self) -> str:
        return f"Skill(name={self.name})"


@dataclass
class SkillBundle:
    """load() 返回的一次性加载快照（与 skill 本身分离）"""

    skill: Skill
    content: str                    # 注入给 LLM 的完整内容（正文 + 材料清单）
    references: List[str] = field(default_factory=list)
    scripts: List[str] = field(default_factory=list)

    def render(self) -> str:
        """渲染注入内容"""
        parts = [self.content]
        if self.references:
            parts.append("==可用参考文件==")
            parts.extend(f"- {r}" for r in self.references)
        if self.scripts:
            parts.append("==可用脚本==")
            parts.extend(f"- {s}" for s in self.scripts)
        return "\n".join(parts)