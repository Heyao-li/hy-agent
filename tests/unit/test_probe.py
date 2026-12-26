"""回滚实测探针：区间解析、测试文件识别、标签合并（不真跑 pytest）"""
import json
from pathlib import Path

import evals.probe_tests as probe


def test_split_base_accepts_range_and_single_commit():
    assert probe.split_base("A..B") == ("A", "B")
    assert probe.split_base("2f7fa1e~1..2f7fa1e") == ("2f7fa1e~1", "2f7fa1e")
    assert probe.split_base("abc123") == ("abc123~1", "abc123")


def test_is_test_file_excludes_helpers():
    assert probe.is_test_file("tests/unit/test_trace.py")
    assert probe.is_test_file("test_simple_agent.py")
    assert probe.is_test_file("pkg/foo_test.py")
    # 测试基础设施不是"能跑的测试文件"
    assert not probe.is_test_file("tests/e2e_mcp_server.py")
    assert not probe.is_test_file("tests/conftest.py")
    assert not probe.is_test_file("src/hy_agent/tracing.py")

    # 但回滚时要连辅助脚本一起留住，否则测试环境被我们改坏
    assert probe.is_test_path("tests/e2e_mcp_server.py")
    assert probe.is_test_path("tests/conftest.py")


def test_merge_labels_unions_failed_and_changed_tests(tmp_path):
    task = {"base": "A..B", "labels": {"affected": None, "tests": None}}
    outcome = {
        "status": "ok",
        "failed": ["tests/unit/test_a.py"],
        "changed_tests": ["tests/unit/test_a.py", "tests/unit/test_b.py"],
        "rolled_back": ["src/x.py"],
        "tail": "1 failed, 3 passed",
    }

    probe.merge_labels(task, outcome)

    assert task["labels"]["tests"] == ["tests/unit/test_a.py", "tests/unit/test_b.py"]
    assert task["labels"]["affected"] is None   # 不替人下结论
    assert task["tests_source"] == "revert-probe"
    assert task["labels_probe"]["failed"] == ["tests/unit/test_a.py"]


def test_tasks_json_semantics_are_explicit():
    """None=未标注，[]=标注为没有；混淆会让「正确答案是空集」被当成未标注"""
    payload = json.loads(
        (Path(__file__).resolve().parents[2] / "evals" / "impact" / "tasks.json").read_text(
            encoding="utf-8"
        )
    )
    for task in payload["tasks"]:
        labels = task.get("labels") or {}
        for key in ("affected", "tests"):
            assert key in labels, f"{task['base']} 缺 {key}"
            assert labels[key] is None or isinstance(labels[key], list)
