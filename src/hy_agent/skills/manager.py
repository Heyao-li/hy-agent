"""SkillManager - 扫描、索引、安全加载技能（无状态，可全局共享）"""
from pathlib import Path
from typing import Dict, List, Optional

from ..core.logger import get_logger
from .frontmatter import parse_frontmatter
from .model import Skill, SkillBundle
from .runner import SkillScriptRunner

logger = get_logger(__name__)


class SkillError(Exception):
    """技能系统通用错误"""


class SkillNotFoundError(SkillError):
    """技能不存在"""


class SkillSecurityError(SkillError):
    """路径越界等安全问题"""


class SkillManager:
    """管理技能：启动扫描、索引描述、懒加载、引用与脚本安全执行

    专注只读能力，不保存任何会话状态（状态由 SkillSession 持有），
    因此可被多个 agent 安全共享。

    运行模式：
    - init 时 build_index() 全量扫描 skills_dir 下所有 <name>/skill.md，仅记录元信息
    - describe_for_prompt() 生成只有 name+description 的索引文本，注入系统提示词
    - load(name) 读取 skill.md 正文 + 材料清单，返回 SkillBundle
    - read_reference / run_script 由 load_reference / run_skill_script 工具调用
    """

    def __init__(self, skills_dir: str | Path = "skills"):
        self.skills_dir = Path(skills_dir)
        self._skills: Dict[str, Skill] = {}
        self._runner = SkillScriptRunner()
        self.build_index()

    # ---------------- 扫描阶段 ----------------

    def build_index(self) -> None:
        """扫描 skills_dir 下所有 <name>/skill.md，注册技能"""
        self._skills.clear()

        if not self.skills_dir.exists() or not self.skills_dir.is_dir():
            logger.warning(f"技能目录不存在或不是目录: {self.skills_dir}")
            return

        count = 0
        for skill_dir in sorted(self.skills_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "skill.md"
            if not skill_md.is_file():
                continue
            try:
                skill = self._scan_skill(skill_dir)
                self._skills[skill.name] = skill
                count += 1
            except Exception as e:
                logger.error(f"扫描技能失败 {skill_dir}: {e}")

        logger.info(f"技能扫描完成: 共 {count} 个技能, 目录: {self.skills_dir}")

    def _scan_skill(self, skill_dir: Path) -> Skill:
        skill_dir = skill_dir.resolve()
        skill_md = skill_dir / "skill.md"
        text = skill_md.read_text(encoding="utf-8")
        metadata, body = parse_frontmatter(text)

        name = metadata.get("name") or skill_dir.name
        description = metadata.get("description") or ""

        references_dir = skill_dir / "references"
        scripts_dir = skill_dir / "scripts"
        references = self._list_files(references_dir)
        scripts = self._list_files(scripts_dir)

        return Skill(
            name=name,
            path=skill_dir,
            description=description,
            body=body,
            metadata=metadata,
            references=references,
            scripts=scripts,
        )

    @staticmethod
    def _list_files(directory: Path) -> List[str]:
        if not directory.is_dir():
            return []
        return [p.name for p in sorted(directory.iterdir()) if p.is_file()]

    # ---------------- 查询阶段 ----------------

    def get(self, name: str) -> Optional[Skill]:
        return self._skills.get(name)

    def list_skills(self) -> List[Skill]:
        return list(self._skills.values())

    def list_names(self) -> List[str]:
        return list(self._skills.keys())

    def describe_for_prompt(self) -> str:
        """生成技能索引文本（仅 name + description），供注入系统提示词"""
        if not self._skills:
            return ""
        lines = ["## 可用技能(当用户需求匹配某技能时,调用 load_skill 加载详情):"]
        for skill in sorted(self._skills.values(), key=lambda s: s.name):
            lines.append(f"- {skill.name}: {skill.description}")
        lines.append("再次强调:技能详情需通过 load_skill 工具加载后才可使用。")
        return "\n".join(lines)

    # ---------------- 加载阶段 ----------------

    def load(self, name: str) -> SkillBundle:
        """加载技能：读取正文 + 材料清单（不修改会话状态）"""
        skill = self._resolve(name)
        return SkillBundle(
            skill=skill,
            content=f"# 技能 [{skill.name}] 执行手册\n\n{skill.body}".strip(),
            references=list(skill.references),
            scripts=list(skill.scripts),
        )

    def read_reference(self, name: str, file_name: str) -> str:
        """安全读取技能 references/ 目录下的文件内容

        Raises:
            SkillSecurityError: 文件名带路径穿越或不位于 references 目录
            SkillError: 文件不存在
        """
        skill = self._resolve(name)
        ref_path = self._resolve_safe(skill, "references", file_name)
        try:
            return ref_path.read_text(encoding="utf-8")
        except OSError as e:
            raise SkillError(f"读取参考文件失败 {file_name}: {e}") from e

    async def run_script(
        self,
        name: str,
        file_name: str | None = None,
        args: Optional[dict] = None,
        timeout: Optional[int] = None,
    ) -> dict:
        """安全执行技能 scripts/ 目录下的脚本

        Raises:
            SkillSecurityError: 文件名不位于 scripts 目录
            SkillError: 文件不存在
        """
        skill = self._resolve(name)
        script_path = self._resolve_safe(skill, "scripts", file_name)
        timeout = timeout or skill.timeout
        logger.debug(
            f"执行技能 {name} 脚本: {file_name}, 超时={timeout}s, 参数={args or {}}"
        )
        return await self._runner.run_with_args(script_path, args=args, timeout=timeout)

    # ---------------- 内部工具 ----------------

    def _resolve(self, name: str) -> Skill:
        skill = self._skills.get(name)
        if not skill:
            available = ", ".join(sorted(self._skills)) if self._skills else "无"
            raise SkillNotFoundError(f"技能 '{name}' 不存在, 可用技能: {available}")
        return skill

    def _resolve_safe(self, skill: Skill, subdir: str, file_name: str | None) -> Path:
        """校验 file_name 位于 skill.path/subdir 下，防目录穿越"""
        if not file_name:
            raise SkillError(f"缺少{subdir}下的文件名")

        base = skill.path
        target = (base / file_name).resolve()
        allowed = (base / subdir).resolve()

        # 必须先位于技能目录内，再位于子目录内
        if not target.is_relative_to(base):
            raise SkillSecurityError(f"路径越界: {file_name}")
        if not target.is_relative_to(allowed):
            raise SkillSecurityError(f"只允许访问 {subdir}/ 目录: {file_name}")
        if not target.is_file():
            raise SkillError(f"文件不存在: {file_name}")

        return target
