"""`hy impact`：静态引擎、报告解析、评测指标、CLI 端到端"""
import json

from evals.metrics import aggregate, evaluate_task, normalize_paths, prf
from hy_agent.cli import main
from hy_agent.tasks.impact import parse_agent_report, static_impact

CORE = """def add(a, b):
    return a + b
"""
USE = """from pkg.core import add


def twice(x):
    return add(x, x)
"""
TEST = """from pkg.core import add


def test_add():
    assert add(1, 2) == 3
"""


def seed(repo):
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/core.py", CORE)
    repo.write("pkg/use.py", USE)
    repo.write("tests/test_core.py", TEST)
    repo.commit("init")
    repo.write("pkg/core.py", CORE.replace("a + b", "b + a"))
    repo.commit("swap")


def test_static_impact_finds_dependents_and_tests(git_repo):
    seed(git_repo)

    report = static_impact(git_repo.root, "HEAD~1..HEAD")

    assert report.engine == "static"
    assert report.changed == ["pkg/core.py"]
    assert "pkg/use.py" in report.affected
    assert "tests/test_core.py" in report.affected
    assert report.tests == ["tests/test_core.py"]
    assert report.symbols == {"pkg/core.py": ["add"]}
    assert any("pkg/core.py:1" in e for e in report.evidence)


def test_static_impact_flags_missing_tests(git_repo):
    git_repo.write("lonely.py", "def f():\n    return 1\n")
    git_repo.commit("first")
    git_repo.write("lonely.py", "def f():\n    return 2\n")
    git_repo.commit("second")

    report = static_impact(git_repo.root, "HEAD~1..HEAD")

    assert report.tests == []
    assert any("没有找到" in r for r in report.risks)


def test_report_markdown_has_sections(git_repo):
    seed(git_repo)
    md = static_impact(git_repo.root, "HEAD~1..HEAD").to_markdown()
    for section in ("变更文件", "受影响文件", "受影响符号", "建议测试"):
        assert section in md


def test_parse_agent_report_reads_json_block():
    text = """先看了一下 diff，结论如下：

```json
{"affected": ["pkg/core.py", "pkg/use.py"], "tests": ["tests/test_core.py"],
 "risks": ["没有覆盖边界值"], "evidence": ["pkg/core.py:1 add"]}
```
"""
    report = parse_agent_report(text, base="HEAD~1")

    assert report.engine == "agent"
    assert report.affected == ["pkg/core.py", "pkg/use.py"]
    assert report.tests == ["tests/test_core.py"]
    assert report.risks == ["没有覆盖边界值"]


def test_parse_agent_report_degrades_without_json():
    report = parse_agent_report("我觉得影响不大")
    assert report.affected == []
    assert any("JSON" in r for r in report.risks)


def test_parse_agent_report_accepts_bare_json():
    report = parse_agent_report(json.dumps({"affected": ["a.py"]}))
    assert report.affected == ["a.py"]


# ---------------- 评测指标 ----------------


def test_prf_basic():
    score = prf(["a.py", "b.py", "./c.py"], ["b.py", "c.py", "d.py"])
    assert score["tp"] == 2
    assert score["fp"] == 1
    assert score["fn"] == 1
    assert score["recall"] == round(2 / 3, 4)
    assert score["precision"] == round(2 / 3, 4)
    assert score["missing"] == ["d.py"]


def test_normalize_paths_dedupes():
    assert normalize_paths(["./a.py", " a.py ", "b.py"]) == ["a.py", "b.py"]


def test_evaluate_task_skips_unlabelled_dimensions():
    scored = evaluate_task({"affected": ["a.py"], "tests": []}, {"affected": ["a.py"]})
    assert scored["files"]["recall"] == 1.0
    assert scored["tests"] is None


def test_evaluate_task_folds_test_node_ids_to_files():
    """agent 常给 `x.py::test_y`，标注只到文件级，不能算误报"""
    scored = evaluate_task(
        {"tests": ["tests/test_a.py::test_one", "tests/test_a.py::test_two", "tests/test_b.py"]},
        {"tests": ["tests/test_a.py"]},
    )
    assert scored["tests"]["tp"] == 1
    assert scored["tests"]["fp"] == 1
    assert scored["tests"]["recall"] == 1.0


def test_evaluate_task_treats_unparsed_report_as_no_answer():
    """超轮次没交 JSON 时，`changed` 并集会让它白拿满分——必须记零"""
    report = {
        "changed": ["a.py", "b.py"],
        "affected": [],
        "tests": [],
        "parsed": False,
    }
    scored = evaluate_task(report, {"affected": ["a.py", "b.py"], "tests": []})

    assert scored["parsed"] is False
    assert scored["files"]["recall"] == 0.0
    assert scored["files"]["precision"] == 0.0


def test_format_table_flags_unparsed_and_truncated_rows():
    from evals.metrics import format_table

    rows = [
        {
            "name": "没交卷",
            "score": {"files": {"recall": 0.0, "precision": 0.0}, "tests": None, "parsed": False},
            "report": {"stop_reason": "max_rounds"},
        },
        {
            "name": "被截断",
            "score": {"files": {"recall": 1.0, "precision": 1.0}, "tests": None, "parsed": True},
            "report": {"stop_reason": "max_rounds"},
        },
    ]
    table = format_table(rows, "agent")

    assert "未解析" in table
    assert "stop=max_rounds" in table


def test_labels_none_means_unlabelled_and_empty_list_is_answered():
    """None=没标，[]=标了「没有」；空集标注必须计分，否则「正确留空」被悄悄跳过"""
    report = {"changed": ["a.py"], "affected": [], "tests": []}

    unlabelled = evaluate_task(report, {"affected": None, "tests": None})
    assert unlabelled["files"] is None
    assert unlabelled["tests"] is None

    answered = evaluate_task(report, {"affected": None, "tests": []})
    assert answered["tests"]["recall"] == 1.0
    assert answered["tests"]["precision"] == 1.0

    over_called = evaluate_task({"tests": ["tests/test_x.py"]}, {"tests": []})
    assert over_called["tests"]["recall"] == 0.0
    assert over_called["tests"]["precision"] == 0.0


def test_aggregate_averages_per_task():
    rows = [
        {"score": {"files": {"recall": 1.0, "precision": 0.5}, "tests": None}},
        {"score": {"files": {"recall": 0.5, "precision": 0.5}, "tests": None}},
    ]
    summary = aggregate(rows)
    assert summary["file_recall"] == 0.75
    assert summary["scored_tasks"] == 2
    assert summary["test_recall"] is None


# ---------------- CLI ----------------


def test_cli_impact_static_prints_markdown(git_repo, capsys):
    seed(git_repo)

    code = main(["impact", "--root", str(git_repo.root), "--base", "HEAD~1..HEAD"])

    out = capsys.readouterr().out
    assert code == 0
    assert "影响分析" in out
    assert "pkg/core.py" in out


def test_cli_impact_json(git_repo, capsys):
    seed(git_repo)

    code = main(
        ["impact", "--root", str(git_repo.root), "--base", "HEAD~1..HEAD", "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["engine"] == "static"
    assert payload["changed"] == ["pkg/core.py"]
