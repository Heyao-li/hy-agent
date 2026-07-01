from ..core.agent import Agent
from ..core.llm import LLM
from ..tools.registry import ToolRegistry
from typing import Optional
from ..core.logger import get_logger

# 全局读取配置单例
logger = get_logger(__name__)


class SimpleAgent(Agent):
    """"
    定义一个最简单的agent，只能执行预定义的工具
    """
    def __init__(self, name: str, llm: LLM, system_prompt:str, tool_registry: Optional[ToolRegistry] = None,enable_tool_calling: bool = True):
        super().__init__(name, llm, system_prompt)
        self.tool_registry = tool_registry
        self.enable_tool_calling = enable_tool_calling

        logger.info(f"SimpleAgent(name={self.name}),初始化完成,tool_registry={self.tool_registry},enable_tool_calling={self.enable_tool_calling}")


    async def run(self, input_text: str, stream: bool = False, **kwargs) -> str:
        """
        重写的运行方法 - 实现简单对话逻辑，支持可选工具调用
        """

        logger.info(f"SimpleAgent(name={self.name}),开始运行,输入文本:{input_text}")

        # 初始化消息列表
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": input_text}
        ]







