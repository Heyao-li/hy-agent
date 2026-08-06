"""hy-agent：模块化、可插拔的 Agent 框架

架构:
- context   : 上下文枢纽（统一管理 tool/mcp/skill/提示词/历史/DCP，组装单次大模型调用）
- core      : 基础构件（Agent 基类 / LLM / Message / 日志）
- tools     : 工具系统
- skills    : 技能系统
- mcp       : Model Context Protocol 集成
- agents    : 具体 Agent 定义
"""
from .agents.simple_agent import SimpleAgent
from .context import Context, DCP, History, LLMCall, Provider
from .core.agent import Agent
from .core.llm import LLM
from .core.message import Message

__all__ = [
    "Agent",
    "SimpleAgent",
    "Context",
    "Provider",
    "History",
    "DCP",
    "LLMCall",
    "LLM",
    "Message",
]

__version__ = "0.2.0"