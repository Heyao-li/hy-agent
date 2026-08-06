"""（兼容层）组件协议已迁移至 hy_agent.context.providers

为保证旧导入路径可用，此处仅做再导出。
"""
from ..context.providers import (
    Component,
    PromptProvider as SystemPromptComponent,
    Provider,
    ToolComponent,
    ToolProvider,
)

__all__ = [
    "Component",
    "Provider",
    "SystemPromptComponent",
    "ToolComponent",
    "ToolProvider",
]