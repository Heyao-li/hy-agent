"""skill.md frontmatter parser

解析 skill.md 顶部 `---` 分隔的 YAML 风格元数据块。
当前实现覆盖本项目所需的最小 YAML 子集：
- 标量（字符串、整数、浮点数、布尔值）
- 字符串列表（`[]` 或 `[a, b]`）
- 多行块（`key:` 后跟缩进内容）
- 注释（`#`）
"""
import re
from typing import Any, Tuple, Dict, List

_DELIMITER = "---"


def _parse_scalar(value: str) -> Any:
    """解析单个标量值"""
    value = value.strip()
    if value == "":
        return value

    # 布尔值
    if value.lower() in ("true", "false"):
        return value.lower() == "true"

    # 整数 / 浮点数
    if re.fullmatch(r"-?\d+", value):
        try:
            return int(value)
        except ValueError:
            pass
    if re.fullmatch(r"-?\d+\.\d+", value):
        try:
            return float(value)
        except ValueError:
            pass

    # 去掉首尾引号
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]

    return value


def _split_list(inner: str) -> List[str]:
    """按逗号切分列表内容，引号内的内容视为整体"""
    parts: List[str] = []
    buf: List[str] = []
    quote: str | None = None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return [p for p in parts if p]


def _parse_value(value: str) -> Any:
    """解析值：可能是列表或标量"""
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(p) for p in _split_list(inner)]
    return _parse_scalar(value)


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """解析 skill.md 文本中的 frontmatter

    Args:
        text: skill.md 完整内容

    Returns:
        (frontmatter_dict, body_text): 元数据字典 + 去除 frontmatter 后的正文
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != _DELIMITER:
        return {}, text.strip()

    # 找到结束的 ---
    end_index = None
    for i in range(1, len(lines)):
        if lines[i].strip() == _DELIMITER:
            end_index = i
            break

    if end_index is None:
        # 没有闭合的 ---，视为无 frontmatter
        return {}, text.strip()

    header = lines[1:end_index]
    body = "\n".join(lines[end_index + 1:]).strip()

    metadata: Dict[str, Any] = {}
    i = 0
    while i < len(header):
        raw = header[i]
        stripped = raw.strip()

        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        if ":" not in stripped:
            i += 1
            continue

        key, _, value = stripped.partition(":")
        key = key.strip()
        value = value.strip()

        # 多行值：`key:` 为空，后续缩进行都属于它
        if value == "":
            block_lines: List[str] = []
            j = i + 1
            while j < len(header) and (header[j].startswith((" ", "\t"))):
                if header[j].strip() and not header[j].strip().startswith("#"):
                    block_lines.append(header[j].strip())
                j += 1
            metadata[key] = "\n".join(block_lines)
            i = j
        else:
            metadata[key] = _parse_value(value)
            i += 1

    return metadata, body