"""技能系统内置工具：load_skill / load_reference / run_skill_script

把 SkillSession 能力暴露为 OpenAI function calling 工具。
工具绑定的是会话态 session，因此多 agent 各自持有独立激活状态。
"""
from typing import Any, Dict, List, Optional

from ..core.logger import get_logger
from ..tools.base import Tool
from .manager import SkillError, SkillNotFoundError, SkillSecurityError
from .session import SkillSession

logger = get_logger(__name__)


def _skill_error_message(e: Exception) -> str:
    """统一错误回填格式"""
    return f"[技能错误] {e}"


class LoadSkillTool(Tool):
    """加载技能：将技能执行手册注入上下文并激活（会话内）"""

    def __init__(self, session: SkillSession):
        super().__init__(
            name="load_skill",
            description=(
                "加载技能的完整执行手册。当用户需求匹配某个已列出技能时调用；"
                "加载后该技能的手册将注入上下文，且可进一步调用 load_reference / run_skill_script。"
            ),
            parameters={
                "skill_name": {
                    "type": "string",
                    "description": "要加载的技能名称（来自可用技能列表）",
                    "required": True,
                }
            },
        )
        self._session = session

    async def execute(self, skill_name: str, **kwargs) -> str:
        try:
            if self._session.is_active(skill_name):
                return f"技能 '{skill_name}' 已加载并处于激活状态, 无需重复加载。"
            bundle = self._session.load(skill_name)
            return bundle.render()
        except SkillNotFoundError as e:
            return _skill_error_message(e)


class LoadReferenceTool(Tool):
    """读取技能 references/ 参考文件"""

    def __init__(self, session: SkillSession):
        super().__init__(
            name="load_reference",
            description=(
                "读取已加载技能目录下 references/ 中的参考文件内容。"
                "仅当技能执行手册提示需要阅读某参考文件时调用。"
            ),
            parameters={
                "skill_name": {
                    "type": "string",
                    "description": "技能名称",
                    "required": True,
                },
                "file_name": {
                    "type": "string",
                    "description": "参考文件相对路径（须位于 references/ 下，如 references/methodology.md）",
                    "required": True,
                },
            },
        )
        self._session = session

    async def execute(self, skill_name: str, file_name: str, **kwargs) -> str:
        try:
            content = self._session.read_reference(skill_name, file_name)
            return f"[技能 {skill_name} 参考文件: {file_name}]\n\n{content}"
        except (SkillError, SkillNotFoundError, SkillSecurityError) as e:
            return _skill_error_message(e)


class RunSkillScriptTool(Tool):
    """执行技能 scripts/ 脚本"""

    def __init__(self, session: SkillSession):
        super().__init__(
            name="run_skill_script",
            description=(
                "执行已加载技能目录下 scripts/ 中的脚本并获取输出。"
                "仅当技能执行手册提示需要运行脚本时调用。参数含可选 positional 列表与 kwargs 键值。"
            ),
            parameters={
                "skill_name": {
                    "type": "string",
                    "description": "技能名称",
                    "required": True,
                },
                "file_name": {
                    "type": "string",
                    "description": "脚本文件相对路径（须位于 scripts/ 下，如 scripts/rank.py）",
                    "required": True,
                },
                "args": {
                    "type": "object",
                    "description": (
                        "可选执行参数。支持 {'positional': [值1, 值2]} 作为位置参数,"
                        "其它键值作为关键字参数以 --key=value 传入"
                    ),
                    "required": False,
                },
                "timeout": {
                    "type": "integer",
                    "description": "可选超时秒数，默认取技能 frontmatter 的 timeout",
                    "required": False,
                },
            },
        )
        self._session = session

    async def execute(
        self,
        skill_name: str,
        file_name: str,
        args: Optional[dict] = None,
        timeout: Optional[int] = None,
        **kwargs,
    ) -> str:
        try:
            result = await self._session.run_script(
                skill_name, file_name=file_name, args=args, timeout=timeout
            )
            return self._format_result(skill_name, file_name, result)
        except (SkillError, SkillNotFoundError, SkillSecurityError) as e:
            return _skill_error_message(e)

    @staticmethod
    def _format_result(skill_name: str, file_name: str, result: Dict[str, Any]) -> str:
        header = f"[技能 {skill_name} 脚本 {file_name} 执行结果]"
        lines = [header]
        if result.get("stderr"):
            lines.append(f"--- stderr | 退出码: {result.get('returncode')} ---")
            lines.append(result["stderr"].strip())
        lines.append("--- stdout ---")
        stdout = result.get("stdout", "").strip()
        lines.append(stdout if stdout else "（无输出）")
        return "\n".join(lines)


def create_skill_tools(session: SkillSession) -> List[Tool]:
    """创建技能系统的三个内置工具（绑定给定会话）"""
    return [
        LoadSkillTool(session),
        LoadReferenceTool(session),
        RunSkillScriptTool(session),
    ]