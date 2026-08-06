"""DCP - 上下文压缩（Context Compression）

职责：在历史信息注入单次大模型调用前，对超长历史做压缩/裁剪/摘要，
控制 token 成本。目前为占位实现，后续可接入具体策略
（摘要压缩、滑动窗口、关键信息抽取等）。

Context 只依赖 DCP 的 compress 接口，具体算法可插拔替换。
"""
from typing import List

from ..core.message import Message
from ..core.logger import get_logger

logger = get_logger(__name__)


class DCP:
    """上下文压缩器（占位实现，默认不启用）"""

    def __init__(self, enabled: bool = False, max_tokens: int = 0):
        """
        Args:
            enabled: 是否启用压缩。默认关闭，占位阶段不生效。
            max_tokens: 压缩后允许的最大 token 数，0 表示不限制。
        """
        self.enabled = enabled
        self.max_tokens = max_tokens

    async def compress(self, messages: List[Message]) -> List[Message]:
        """压缩历史消息（占位：未实现具体算法，原样返回）"""
        if not self.enabled:
            return messages
        logger.warning("DCP 上下文压缩尚未实现，历史原样注入。")
        return messages