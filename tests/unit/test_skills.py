"""技能系统：扫描 / 索引 / 加载 / 安全边界 / 脚本执行"""
import pytest

from hy_agent.skills import (
    SkillComponent,
    SkillError,
    SkillManager,
    SkillNotFoundError,
    SkillSecurityError,
)
from hy_agent.skills.frontmatter import parse_frontmatter

SKILL_MD = """---
name: demo
description: 演示技能，用于测试
timeout: 10
tags: [a, "b, c"]
---

## 执行流程
1. 读参考文件
2. 跑脚本
"""


@pytest.fixture
def skills_root(tmp_path):
    root = tmp_path / "skills"
    skill_dir = root / "demo"
    (skill_dir / "references").mkdir(parents=True)
    (skill_dir / "scripts").mkdir()
    (skill_dir / "skill.md").write_text(SKILL_MD, encoding="utf-8")
    (skill_dir / "references" / "guide.md").write_text("参考内容", encoding="utf-8")
    (skill_dir / "scripts" / "echo.py").write_text(
        "import sys\nprint(sys.argv[1])\n", encoding="utf-8"
    )
    (skill_dir / "secret.md").write_text("技能根目录文件", encoding="utf-8")
    return root


def test_frontmatter_parse():
    metadata, body = parse_frontmatter(SKILL_MD)
    assert metadata["name"] == "demo"
    assert metadata["timeout"] == 10
    assert metadata["tags"] == ["a", "b, c"]
    assert body.startswith("## 执行流程")


def test_frontmatter_missing_returns_whole_text():
    metadata, body = parse_frontmatter("# 没有 frontmatter")
    assert metadata == {}
    assert body == "# 没有 frontmatter"


def test_scan_and_describe(skills_root):
    manager = SkillManager(skills_root)

    assert manager.list_names() == ["demo"]
    assert manager.get("demo").timeout == 10

    index = manager.describe_for_prompt()
    assert "- demo: 演示技能，用于测试" in index
    assert "load_skill" in index


def test_missing_dir_is_not_fatal(tmp_path):
    manager = SkillManager(tmp_path / "nope")
    assert manager.list_names() == []
    assert manager.describe_for_prompt() == ""


def test_load_and_session_activation(skills_root):
    component = SkillComponent(SkillManager(skills_root))

    assert component.provide_context().count("load_skill") >= 1
    assert "执行流程" not in component.provide_context()

    bundle = component.session.load("demo")
    assert "执行流程" in bundle.render()
    assert bundle.references == ["guide.md"]
    assert bundle.scripts == ["echo.py"]
    assert component.session.active_names() == ["demo"]
    # 激活后正文持续注入上下文
    assert "执行流程" in component.provide_context()
    assert len(component.provide_tools()) == 3


def test_unknown_skill(skills_root):
    manager = SkillManager(skills_root)
    with pytest.raises(SkillNotFoundError):
        manager.load("nope")


def test_read_reference(skills_root):
    manager = SkillManager(skills_root)
    assert manager.read_reference("demo", "references/guide.md") == "参考内容"

    # 不在 references/ 下
    with pytest.raises(SkillSecurityError):
        manager.read_reference("demo", "secret.md")

    # 目录穿越
    with pytest.raises(SkillSecurityError):
        manager.read_reference("demo", "../../../etc/passwd")

    # 文件不存在
    with pytest.raises(SkillError):
        manager.read_reference("demo", "references/missing.md")


async def test_run_script(skills_root):
    manager = SkillManager(skills_root)
    result = await manager.run_script(
        "demo", "scripts/echo.py", args={"positional": ["hello"]}
    )
    assert result["success"] is True
    assert "hello" in result["stdout"].strip()

    with pytest.raises(SkillSecurityError):
        await manager.run_script("demo", "references/guide.md")


async def test_skill_tools_end_to_end(skills_root):
    component = SkillComponent(SkillManager(skills_root))
    tools = {t.name: t for t in component.provide_tools()}

    text = await tools["load_skill"].execute(skill_name="demo")
    assert "执行流程" in text

    # 重复加载提示已激活
    again = await tools["load_skill"].execute(skill_name="demo")
    assert "已加载" in again

    ref = await tools["load_reference"].execute(
        skill_name="demo", file_name="references/guide.md"
    )
    assert "参考内容" in ref

    out = await tools["run_skill_script"].execute(
        skill_name="demo", file_name="scripts/echo.py", args={"positional": ["hi"]}
    )
    assert "hi" in out

    # 错误以文本回填，不向 agent 抛异常
    err = await tools["load_skill"].execute(skill_name="nope")
    assert "[技能错误]" in err
