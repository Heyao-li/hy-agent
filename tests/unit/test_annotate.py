"""标注器：候选生成、交互决策、写回、跳过与手动补充"""
import json

import evals.annotate as annotate

CORE = "def add(a, b):\n    return a + b\n"
USE = "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n"
TEST = "from pkg.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"


def seed(repo):
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/core.py", CORE)
    repo.write("pkg/use.py", USE)
    repo.write("tests/test_core.py", TEST)
    repo.commit("init")
    repo.write("pkg/core.py", CORE.replace("a + b", "b + a"))
    repo.commit("swap")
    return {"name": "swap", "base": "HEAD~1..HEAD", "labels": {"affected": [], "tests": []}}


def make_ask(affected_answer="y", test_answer="y", extra=""):
    def ask(prompt: str) -> str:
        if "受影响" in prompt:
            return affected_answer
        if "该跑" in prompt:
            return test_answer
        if "补哪些文件" in prompt:
            return extra
        return ""

    return ask


def test_candidates_split_changed_and_dependents(git_repo):
    task = seed(git_repo)
    changed, dependents, tests = annotate.build_candidates(task, git_repo.root)

    assert changed == ["pkg/core.py"]
    assert "pkg/use.py" in dependents
    assert "tests/test_core.py" in dependents  # 测试也是 import 方
    assert tests == ["tests/test_core.py"]


def test_worksheet_lists_facts_and_leaves_judgement_blank(git_repo):
    """工作单只给事实：diff、候选、判定模板；不许替人下结论"""
    task = seed(git_repo)

    sheet = annotate.worksheet(task, git_repo.root, 1)

    assert "## 1. swap" in sheet
    assert "`pkg/core.py`" in sheet          # 改过的文件
    assert "+    return b + a" in sheet      # diff 原文
    assert "pkg/use.py" in sheet             # 依赖方候选
    assert "tests/test_core.py" in sheet     # 测试候选
    assert "affected:" in sheet and "tests:" in sheet   # 等人工填
    assert "已记录" not in sheet             # 不能出现"已判定"的字样


def test_annotate_accepts_everything(git_repo):
    task = seed(git_repo)

    updated = annotate.annotate_task(
        task, git_repo.root, ask=make_ask(), show=lambda *a, **k: None
    )

    assert updated is not None
    assert updated["labels"]["affected"] == ["pkg/core.py", "pkg/use.py", "tests/test_core.py"]
    assert updated["labels"]["tests"] == ["tests/test_core.py"]
    assert updated["annotator"] == "me"


def test_annotate_rejects_everything_but_keeps_changed(git_repo):
    task = seed(git_repo)

    updated = annotate.annotate_task(
        task,
        git_repo.root,
        ask=make_ask(affected_answer="n", test_answer="n"),
        show=lambda *a, **k: None,
    )

    assert updated["labels"]["affected"] == ["pkg/core.py"]
    assert updated["labels"]["tests"] == []


def test_annotate_supports_extra_files(git_repo):
    task = seed(git_repo)

    updated = annotate.annotate_task(
        task,
        git_repo.root,
        ask=make_ask(affected_answer="n", test_answer="n", extra="README.md docs/x.md"),
        show=lambda *a, **k: None,
    )

    assert updated["labels"]["affected"] == ["pkg/core.py", "README.md", "docs/x.md"]


def test_annotate_can_skip(git_repo):
    task = seed(git_repo)

    result = annotate.annotate_task(
        task, git_repo.root, ask=lambda prompt="": "s", show=lambda *a, **k: None
    )

    assert result is None
    assert task["labels"]["affected"] == []


def test_select_all_remaining(git_repo):
    task = seed(git_repo)

    updated = annotate.annotate_task(
        task,
        git_repo.root,
        ask=make_ask(affected_answer="a", test_answer="a"),
        show=lambda *a, **k: None,
    )

    assert set(updated["labels"]["affected"]) == {
        "pkg/core.py",
        "pkg/use.py",
        "tests/test_core.py",
    }
    assert updated["labels"]["tests"] == ["tests/test_core.py"]


def test_preview_and_evidence(git_repo):
    task = seed(git_repo)

    preview = annotate.diff_preview(git_repo.root, task["base"], "pkg/core.py")
    assert "+    return b + a" in preview

    evidence = annotate.import_evidence(git_repo.root, "pkg/use.py")
    assert "from pkg.core import add" in evidence

    names = annotate.test_names(git_repo.root, "tests/test_core.py")
    assert "test_add" in names


def test_is_labelled_and_roundtrip(tmp_path):
    payload = {"tasks": [{"base": "HEAD~1..HEAD", "labels": {"affected": []}}]}
    path = tmp_path / "tasks.json"
    annotate.save_payload(path, payload)

    loaded = annotate.load_payload(path)
    assert loaded["tasks"][0]["labels"]["affected"] == []
    assert annotate.is_labelled(loaded["tasks"][0]) is False

    loaded["tasks"][0]["labels"]["affected"] = ["a.py"]
    assert annotate.is_labelled(loaded["tasks"][0]) is True


def test_main_writes_back(tmp_path, git_repo, monkeypatch):
    task = seed(git_repo)
    path = tmp_path / "tasks.json"
    annotate.save_payload(path, {"tasks": [task]})

    def fake_annotate(task, root, ask=None, show=None):
        task["labels"] = {"affected": ["pkg/core.py"], "tests": []}
        return task

    monkeypatch.setattr(annotate, "annotate_task", fake_annotate)

    code = annotate.main(["--tasks", str(path), "--root", str(git_repo.root)])

    assert code == 0
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["tasks"][0]["labels"]["affected"] == ["pkg/core.py"]
