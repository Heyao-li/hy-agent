from ..core.agent import Agent
from ..core.llm import LLM
from ..tools.registry import ToolRegistry
from typing import Optional
from ..core.logger import get_logger
from ..core.message import Message

# 全局读取配置单例
logger = get_logger(__name__)


class SimpleAgent(Agent):
    """"
    定义一个最简单的agent，只能执行预定义的工具
    """
    MAX_TOOL_ROUNDS = 20
    def __init__(self, name: str, llm: LLM, system_prompt:str, tool_registry: Optional[ToolRegistry] = None,enable_tool_calling: bool = True):
        super().__init__(name, llm, system_prompt)
        self.tool_registry = tool_registry
        self.enable_tool_calling = enable_tool_calling

        logger.info(f"SimpleAgent(name={self.name}),初始化完成,tool_registry={self.tool_registry},enable_tool_calling={self.enable_tool_calling}")


    async def run(self, input_text: str, tool_retries: int = 3, **kwargs) -> str:
        """
         统一入口，仅非流式

        语义说明:
        - 工具调用轮数不设上限(有安全上限防死循环),模型想调多少次调多少次
        - tool_retries 是「某次工具执行失败后,把报错回填给模型让其重新输出」的连续重试次数
        - 一轮中所有工具成功则重置计数;连续失败达到 tool_retries 次则放弃本轮
        """
        logger.info(f"SimpleAgent(name={self.name}),开始运行,输入文本:{input_text}")

        messages = [{"role": "system", "content": self.get_enhanced_system_prompt()}]
        if self._history:
            messages.extend({"role": mes.role, "content": mes.content} for mes in self._history)
        messages.append({"role": "user", "content": input_text})

        tools = self.tool_registry.list_tool_schemas() if (self.enable_tool_calling and self.tool_registry) else None

        final_response = ""
        consecutive_failures = 0
        tool_rounds = 0

        while True:
            response = await self.llm.chat(messages, tools=tools)
            if not response:
                consecutive_failures += 1
                logger.error(
                    f"SimpleAgent(name={self.name}),模型调用失败,第{consecutive_failures}次(共允许{tool_retries}次)"
                )
                if consecutive_failures >= tool_retries:
                    break
                continue

            if response["tool_calls"]:
                tool_rounds += 1
                if tool_rounds > self.MAX_TOOL_ROUNDS:
                    logger.error(
                        f"SimpleAgent(name={self.name}),工具调用轮次超过安全上限:{self.MAX_TOOL_ROUNDS}"
                    )
                    break
                messages.append(response["message"])
                logger.debug(f"检测到 {len(response['tool_calls'])} 个工具调用:{response['tool_calls']}")

                round_failed = False
                for call in response["tool_calls"]:
                    ok, content = await self._execute_tool_call(call["name"], call["arguments"])
                    if not ok:
                        round_failed = True
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": content,
                    })

                if round_failed:
                    consecutive_failures += 1
                    if consecutive_failures >= tool_retries:
                        logger.error(
                            f"SimpleAgent(name={self.name}),工具调用连续失败{consecutive_failures}次,达到重试上限,放弃"
                        )
                        final_response = "工具调用连续失败,请稍后重试或换个问法"
                        break
                    # 报错已作为 role=tool 的内容回填,模型下一轮看到报错会修正后重新输出
                    logger.warning(
                        f"SimpleAgent(name={self.name}),本轮有工具执行失败,回填报错让模型重试(第{consecutive_failures}次)"
                    )
                    continue

                consecutive_failures = 0
                continue

            final_response = response["content"] or ""
            break

        if not final_response:
            final_response = "未获取到模型回复"

        self.add_message(Message(role="user", content=input_text))
        self.add_message(Message(role="assistant", content=final_response))

        logger.info(f"SimpleAgent(name={self.name}),运行完成,输出文本:{final_response}")

        return final_response

    def get_enhanced_system_prompt(self) -> str:
        """
        获取系统提示词，工具信息由原生 function calling 的 tools schema 承载
        """
        return self.system_prompt or "你是一个有用的Ai助手"
    

    async def _execute_tool_call(self, tool_name: str, parameters: dict) -> tuple:
        """
        原生工具调用执行,返回 (是否成功, 要回填给模型的 tool content)

        - 成功: (True, 工具结果文本)
        - 失败: (False, 报错信息文本) —— 供 run 回填让模型重新输出
        """
        if not self.tool_registry:
            return False, "工具注册器未初始化"
        try:
            result = await self.tool_registry.execute_tool(tool_name, parameters)
            return True, f"工具 {tool_name} 执行结果:\n{result}"

        except Exception as e:
            return False, f"工具 {tool_name} 执行失败(报错信息请参考以下内容修正后再试):\n{str(e)}"
        
    def add_tool(self, tool) -> None:
        """添加工具到Agent（便利方法）"""
        if not self.tool_registry:
            self.tool_registry = ToolRegistry()
            self.enable_tool_calling = True

        self.tool_registry.register_tool(tool)
        print(f"工具 '{tool.name}' 已添加")

    def has_tools(self) -> bool:
        """检查是否有可用工具"""
        return self.enable_tool_calling and self.tool_registry is not None
    
    def remove_tool(self, tool_name: str) -> bool:
        """移除工具（便利方法）"""
        if self.tool_registry:
            self.tool_registry.unregister(tool_name)
            return True
        return False
    
    def list_tools(self) -> list:
        """列出所有可用工具"""
        if self.tool_registry:
            return self.tool_registry.list_tools()
        return []







