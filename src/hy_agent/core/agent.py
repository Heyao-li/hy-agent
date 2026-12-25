"""Agent基类"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from ..core.logger import get_logger
from .llm import LLM
from .message import Message, MessageRole

if TYPE_CHECKING:
    from ..context import Context, LLMCall

logger = get_logger(__name__)


class Agent(ABC):
    """Agent基类：持有 Context，任何组件可插拔"""

    MAX_TOOL_ROUNDS = 20

    def __init__(
        self,
        name: str,
        llm: LLM,
        context: Optional[Context] = None,
    ):
        self.name = name
        self.llm = llm
        self.context = context or Context()

    # ---------------- 上下文代理 ----------------

    def add_component(self, component) -> None:
        """装配一个组件（工具/技能/提示词）到上下文"""
        self.context.add_provider(component)

    def add_provider(self, provider) -> None:
        """装配一个 Provider 到上下文"""
        self.context.add_provider(provider)

    def add_system_prompt(self, prompt: str) -> None:
        """快捷：追加一条提示词组件"""
        self.context.add_system_prompt(prompt)

    def add_message(self, role: MessageRole, content: str) -> None:
        """添加消息到历史记录"""
        self.context.add_message(role, content)

    def clear_history(self) -> None:
        """清空历史记录"""
        self.context.clear_history()

    def get_history(self) -> List[Message]:
        """获取历史记录"""
        return self.context.get_history()

    # ---------------- 主入口 ----------------

    @abstractmethod
    async def run(self, input_text: str, stream: bool = False, **kwargs) -> str:
        """运行Agent"""
        pass

    # ---------------- 生命周期 ----------------

    async def close(self) -> None:
        """收尾：触发全部组件 teardown（释放 MCP 连接等）"""
        await self.context.close()

    async def __aenter__(self) -> "Agent":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    # ---------------- 通用工具循环 ----------------

    async def run_tool_loop(
        self,
        input_text: str,
        tool_retries: int = 3,
        max_tool_rounds: Optional[int] = None,
    ) -> str:
        """通用"调用LLM -> 执行工具 -> 回填结果"循环

        任何 agent 只要依赖 Context，即可复用此循环执行工具调用。

        语义说明:
        - 工具调用轮数不设上限(有安全上限防死循环),模型想调多少次调多少次
        - tool_retries 是「某次工具执行失败后,把报错回填给模型让其重新输出」的连续重试次数
        - 一轮中所有工具成功则重置计数;连续失败达到 tool_retries 次则放弃本轮
        """
        logger.info(f"Agent(name={self.name}),开始运行,输入文本:{input_text}")

        await self.context.prepare_all()

        call: LLMCall = await self.context.build_call(input_text)
        messages = call.messages
        tools = call.tools
        max_rounds = max_tool_rounds or self.MAX_TOOL_ROUNDS
        registry = self.context.build_tools_registry()

        final_response = ""
        consecutive_failures = 0
        tool_rounds = 0

        while True:
            response = await self.llm.chat(messages, tools=tools)
            if not response:
                consecutive_failures += 1
                logger.error(
                    f"Agent(name={self.name}),模型调用失败,第{consecutive_failures}次(共允许{tool_retries}次)"
                )
                if consecutive_failures >= tool_retries:
                    break
                continue

            if response["tool_calls"]:
                if not tools:
                    final_response = response["content"] or ""
                    break

                tool_rounds += 1
                if tool_rounds > max_rounds:
                    logger.error(
                        f"Agent(name={self.name}),工具调用轮次超过安全上限:{max_rounds}"
                    )
                    break
                messages.append(response["message"])
                logger.debug(
                    f"检测到 {len(response['tool_calls'])} 个工具调用:{response['tool_calls']}"
                )

                round_failed = False
                for tool_call in response["tool_calls"]:
                    ok, content = await self._execute_tool_call(registry, tool_call)
                    if not ok:
                        round_failed = True
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call["id"],
                        "content": content,
                    })

                if round_failed:
                    consecutive_failures += 1
                    if consecutive_failures >= tool_retries:
                        logger.error(
                            f"Agent(name={self.name}),工具调用连续失败{consecutive_failures}次,达到重试上限,放弃"
                        )
                        final_response = "工具调用连续失败,请稍后重试或换个问法"
                        break
                    # 报错已作为 role=tool 的内容回填,模型下一轮看到报错会修正后重新输出
                    logger.warning(
                        f"Agent(name={self.name}),本轮有工具执行失败,回填报错让模型重试(第{consecutive_failures}次)"
                    )
                    continue

                consecutive_failures = 0
                continue

            final_response = response["content"] or ""
            break

        if not final_response:
            final_response = "未获取到模型回复"

        self.context.add_message("user", input_text)
        self.context.add_message("assistant", final_response)

        logger.info(f"Agent(name={self.name}),运行完成,输出文本:{final_response}")

        return final_response

    async def _execute_tool_call(self, registry, call: Dict[str, Any]) -> tuple:
        """
        工具调用执行,返回 (是否成功, 要回填给模型的 tool content)

        - 成功: (True, 工具结果文本)
        - 失败: (False, 报错信息文本) —— 供回填让模型重新输出
        """
        try:
            result = await registry.execute_tool(call["name"], call.get("arguments"))
            return True, f"工具 {call['name']} 执行结果:\n{result}"
        except Exception as e:
            return False, f"工具 {call['name']} 执行失败(报错信息请参考以下内容修正后再试):\n{str(e)}"

    def __str__(self) -> str:
        return f"Agent(name={self.name})"