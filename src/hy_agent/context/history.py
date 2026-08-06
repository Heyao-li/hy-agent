"""History - 历史信息管理（由 Context 持有）

记录每次用户/助手交互，供注入单次大模型调用。
"""
from typing import List, Optional

from ..core.message import Message, MessageRole


class History:
    """对话历史存储"""

    def __init__(self, messages: Optional[List[Message]] = None, max_size: int = 0):
        """
        Args:
            messages: 初始消息
            max_size: 最大消息条数，0 表示不限制（超出时丢弃最旧的消息）
        """
        self._messages: List[Message] = list(messages or [])
        self.max_size = max_size

    def add(self, role: MessageRole, content: str) -> Message:
        """追加一条消息"""
        msg = Message(content=content, role=role)
        self._messages.append(msg)
        self._trim()
        return msg

    def add_message(self, message: Message) -> None:
        self._messages.append(message)
        self._trim()

    def get(self) -> List[Message]:
        return list(self._messages)

    def to_dicts(self) -> List[dict]:
        """转换为 OpenAI 格式消息列表"""
        return [m.to_dict() for m in self._messages]

    def clear(self) -> None:
        self._messages.clear()

    def __len__(self) -> int:
        return len(self._messages)

    def _trim(self) -> None:
        if self.max_size and len(self._messages) > self.max_size:
            self._messages = self._messages[-self.max_size:]