"""来源置信度排序脚本

用法:
    python rank.py 来源1 来源2 来源3

输出:
    按置信度排序的来源列表
"""
import sys


def score(source: str) -> int:
    """根据来源特征给一个粗略置信度分数"""
    s = source.lower()
    if any(k in s for k in ("政府", "官方", ".gov", "统计局", "工信部")):
        return 10
    if any(k in s for k in ("证券", "研究", "报告", "咨询", "新闻", "日报")):
        return 7
    if "百科" in s or "知道" in s or "论坛" in s or "博客" in s:
        return 4
    return 5


def main() -> None:
    positional = sys.argv[1:]
    if not positional:
        print("未收到来源参数, 用法示例: python rank.py 来源A 来源B 来源C")
        return

    ranked = sorted(positional, key=score, reverse=True)
    print("置信度从高到低排序:")
    for i, item in enumerate(ranked, 1):
        print(f"{i}. {item} (score={score(item)})")


if __name__ == "__main__":
    main()