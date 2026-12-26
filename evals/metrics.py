"""评测指标：把"感觉变好了"变成数字

第一版只做 T1（影响分析）需要的指标：
- 文件级 recall / precision（关注 recall：漏掉受影响文件比多报更糟）
- 测试选择 recall / precision（漏测率 = 1 - recall）
两者都按"任务平均"聚合，而不是把所有文件混在一起算——否则大 commit 会支配结果。

行的结构固定为：
    {"name": 任务名, "score": {...prf...}, "report": {...引擎输出...}}
评测指标与引擎输出分开存，避免字段名撞车（`tests` 既是报告字段也是指标）。
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Sequence


def normalize_paths(paths: Iterable[str]) -> List[str]:
    """统一路径形状：去掉 ./ 前缀与首尾空白，去重保序"""
    seen: Dict[str, None] = {}
    for raw in paths or []:
        path = str(raw).strip().lstrip("./")
        if path:
            seen.setdefault(path, None)
    return list(seen)


def file_of(path: str) -> str:
    """把 `tests/x.py::test_y` 归到文件级（标注规范只到文件）"""
    return str(path).split("::", 1)[0]


def prf(predicted: Sequence[str], truth: Sequence[str]) -> dict:
    """单个任务的 precision / recall / f1

    两边都为空时按 1.0 处理：标注为「没有测试」而引擎也说「没有」，这是全对。
    """
    pred = set(normalize_paths(predicted))
    gold = set(normalize_paths(truth))

    if not pred and not gold:
        return {
            "precision": 1.0, "recall": 1.0, "f1": 1.0,
            "tp": 0, "fp": 0, "fn": 0, "missing": [], "extra": [],
        }

    tp = len(pred & gold)
    fp = len(pred - gold)
    fn = len(gold - pred)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "missing": sorted(gold - pred),
        "extra": sorted(pred - gold),
    }


def evaluate_task(report: dict, labels: dict) -> dict:
    """用一条任务的标注评估一份报告

    labels 形如 {"affected": [...], "tests": [...]}；
    `None` 表示这项没标注（不计入平均），`[]` 表示已标注为「没有」——
    两者必须分开，否则「正确答案是空集」的任务会被悄悄跳过（踩过）。
    文件预测取 `changed + affected` 的并集：变更文件本身一定"受影响"，
    有的引擎只报 changed（static），有的只报 affected（agent）。

    模型没产出可解析 JSON（`parsed=False`）时一律按"没回答"计零：
    否则 `changed` 并集会让一次超轮次、根本没交卷的运行拿满分（踩过）。
    """
    parsed = report.get("parsed", True)
    if parsed:
        predicted_files = list(report.get("changed", [])) + list(report.get("affected", []))
        predicted_tests = [file_of(t) for t in report.get("tests", [])]
    else:
        predicted_files, predicted_tests = [], []

    files = prf(predicted_files, labels.get("affected") or [])
    # 标注只到文件级，节点 id 归并到文件再比（否则 `x.py::test_y` 会被判成误报）
    tests = prf(predicted_tests, [file_of(t) for t in labels.get("tests") or []])

    return {
        "files": files if labels.get("affected") is not None else None,
        "tests": tests if labels.get("tests") is not None else None,
        "parsed": parsed,
    }


def aggregate(rows: List[dict]) -> dict:
    """按任务平均，返回可直接写进 results.md 的汇总"""

    def mean(values: List[float]) -> float | None:
        return round(sum(values) / len(values), 4) if values else None

    scored = [row.get("score") or {} for row in rows]
    file_recall = [s["files"]["recall"] for s in scored if s.get("files")]
    file_precision = [s["files"]["precision"] for s in scored if s.get("files")]
    test_recall = [s["tests"]["recall"] for s in scored if s.get("tests")]
    test_precision = [s["tests"]["precision"] for s in scored if s.get("tests")]

    return {
        "tasks": len(scored),
        "scored_tasks": sum(1 for s in scored if s.get("files") or s.get("tests")),
        "file_scored": len(file_recall),
        "test_scored": len(test_recall),
        "unparsed": sum(1 for s in scored if s.get("parsed") is False),
        "file_recall": mean(file_recall),
        "file_precision": mean(file_precision),
        "test_recall": mean(test_recall),
        "test_precision": mean(test_precision),
        # 漏测率：这里先用 1 - recall 近似；真实漏测率要跑完选中的测试才知道
        "test_miss_rate": None if not test_recall else round(1 - mean(test_recall), 4),
    }


def format_table(rows: List[dict], engine: str) -> str:
    """输出 Markdown 表格（results.md 直接用）"""
    lines = [
        f"### engine = `{engine}`",
        "",
        "| 任务 | 文件 recall | 文件 precision | 测试 recall | 测试 precision | 漏测 | 备注 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        score = row.get("score") or {}
        files = score.get("files") or {}
        tests = score.get("tests") or {}
        lines.append(
            "| {name} | {fr} | {fp} | {tr} | {tp} | {miss} | {note} |".format(
                name=row.get("name", "?"),
                fr=_fmt(files.get("recall")),
                fp=_fmt(files.get("precision")),
                tr=_fmt(tests.get("recall")),
                tp=_fmt(tests.get("precision")),
                miss=", ".join(f"`{m}`" for m in tests.get("missing", [])) or "-",
                note=_note(row),
            )
        )
    return "\n".join(lines)


def _note(row: dict) -> str:
    """把"没交卷/被截断"写在分数旁边，避免把失败读成满分"""
    score = row.get("score") or {}
    if score.get("parsed") is False:
        return "**未解析**（模型没交 JSON）"
    stop = (row.get("report") or {}).get("stop_reason")
    if stop and stop != "completed":
        return f"stop={stop}（结果被截断）"
    return "-"


def _fmt(value) -> str:
    return "-" if value is None else f"{value:.2f}"
