"""context 模块：agent 上下文的唯一枢纽（独立模块）

统一管理 tool / mcp / skill / 提示词 / 历史信息 / 上下文压缩（DCP），
并为单次大模型调用组装完整载荷。
"""
from .context import Context, LLMCall
from .dcp import DCP
from .history import History
from .providers import (
    Component,
    PromptProvider,
    Provider,
    SystemPromptComponent,
    ToolComponent,
    ToolProvider,
)

__all__ = [
    "Context",
    "LLMCall",
    "Provider",
    "Component",
    "PromptProvider",
    "SystemPromptComponent",
    "ToolProvider",
    "ToolComponent",
    "History",
    "DCP",
]