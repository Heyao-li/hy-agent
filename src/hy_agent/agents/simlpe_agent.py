from ..core.agent import Agent
from ..core.llm import LLM
from ..tools.registry import ToolRegistry
from typing import Optional
from ..core.logger import get_logger
from ..core.message import Message
import re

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


    async def run(self, input_text: str, stream: bool = False, tool_retries: int = 3, **kwargs) -> str:
        """
        重写的运行方法 - 实现简单对话逻辑，支持可选工具调用
        """

        logger.info(f"SimpleAgent(name={self.name}),开始运行,输入文本:{input_text}")

        # 初始化消息列表
        messages = []

        # 获取系统提示词，系统提示词应该是agent的系统提示词，包含工具信息
        enhanced_system_prompt = self.get_enhanced_system_prompt()
        messages.append({"role": "system", "content": enhanced_system_prompt})

        #根据历史交流添加信息
        if self._history:
            for mes in self._history:
                messages.append({"role": mes.role, "content": mes.content})

        # 添加用户输入
        messages.append({"role": "user", "content": input_text})

        if not self.enable_tool_calling and not stream:
            response = await self.llm.thinking(messages)
            if response:
                # 记录历史交流
                self.add_message(Message(role="user", content=input_text))
                self.add_message(Message(role="assistant", content=response))
                logger.info(f"SimpleAgent(name={self.name}),运行完成,输出文本:{response}")
            return response
        
        if not self.enable_tool_calling and stream:
            full_text = ""
            async for chunk in self.llm.stream_thinking(messages):
                if chunk is not None:
                    full_text += chunk
                    print(chunk, end="")

            self.add_message(Message(role="user", content=input_text))
            self.add_message(Message(role="assistant", content=full_text))
            logger.info(f"\n\n【流式拼接完整文本】\n{full_text}")
            return full_text
        
        return await self.run_with_tool_calling(messages, input_text, stream, tool_retries, **kwargs)



    def get_enhanced_system_prompt(self) -> str:
        """
        获取增强后的系统提示词，包含工具信息
        """
        base_prompt = self.system_prompt or "你是一个有用的Ai助手"

        if not self.enable_tool_calling or not self.tool_registry:
            return base_prompt
        
        #获取工具描述
        tool_descriptions = self.tool_registry.get_tool_descriptions()
        if not tool_descriptions or tool_descriptions == "暂无可用工具":
            return base_prompt
        
        tools_section = "\n\n## 可用工具\n"
        tools_section += "你可以使用以下工具来帮助回答问题:\n"
        tools_section += tool_descriptions + "\n"

        tools_section += "\n## 工具调用格式\n"
        tools_section += "当需要使用工具时，请使用以下格式:\n"
        tools_section += "`[TOOL_CALL:{tool_name}:{parameters}]`\n"
        tools_section += "例如:`[TOOL_CALL:search:Python编程]` 或 `[TOOL_CALL:memory:recall=用户信息]`\n\n"
        tools_section += "工具调用结果会自动插入到对话中，然后你可以基于结果继续回答。\n"

        
        return base_prompt + tools_section
    
    async def run_with_tool_calling(self, messages: list, input_text: str, stream: bool = False, tool_retries: int = 3, **kwargs) -> str:
        """
        重写的运行方法 - 实现简单对话逻辑，支持可选工具调用
        """
        current_iter = 0
        final_response = ""

        while current_iter < tool_retries:
            current_iter += 1

            if stream:
                response = ""
                async for chunk in self.llm.stream_thinking(messages):
                    if chunk is not None:
                        response += chunk
                        print(chunk, end="")
                logger.debug(f"\n\n【流式拼接完整文本】\n{response}")
            else:
                response = await self.llm.thinking(messages)
                logger.debug(f"\n\n【非流式拼接完整文本】\n{response}")

            # 检查是否有工具调用
            tool_calls = self._parse_tool_calls(response)
            if tool_calls:
                # 处理工具调用
                logger.debug(f"检测到 {len(tool_calls)} 个工具调用,工具调用列表:{tool_calls}")
                # 执行所有工具调用并且收集结果
                tool_results = []
                clean_response = response
                for call in tool_calls:
                    result = await self._execute_tool_call(call['tool_name'], call['parameters'])
                    tool_results.append(result)
                    # 从响应中移除工具调用标记
                    clean_response = clean_response.replace(call['original'], "")

                # 构建包含工具结果的消息
                messages.append({"role": "assistant", "content": clean_response})

                # 添加工具结果
                tool_results_text = "\n\n".join(tool_results)
                messages.append({"role": "user", "content": f"工具执行结果:\n{tool_results_text}\n\n请基于这些结果给出完整的回答。"})

                continue

            final_response = response
            break
        
        if current_iter >= tool_retries and not final_response:
            final_response = self.llm.thinking(messages)

        self.add_message(Message(role="user", content=input_text))
        self.add_message(Message(role="assistant", content=final_response))

        logger.info(f"SimpleAgent(name={self.name}),运行完成,输出文本:{final_response}")

        return final_response
    

    def _parse_tool_calls(self, response: str) -> list:
        """
        从响应中解析工具调用
        """
        tool_calls = []
        pattern = r'\[TOOL_CALL:([^:]+):([^\]]+)\]'
        matches = re.findall(pattern, response)
        for tool_call in matches:
            tool_name, parameters = tool_call
            tool_calls.append({"original": f"[TOOL_CALL:{tool_name}:{parameters}]", "tool_name": tool_name, "parameters": parameters})
        return tool_calls


    async def _execute_tool_call(self, tool_name: str, parameters: str) -> str:
        """
        执行工具调用
        """
        if not self.tool_registry:
            return "工具注册器未初始化"
        try:
            result = await self.tool_registry.execute_tool(tool_name, parameters)
            return f"工具 {tool_name} 执行结果:\n{result}"

        except Exception as e:
            return f"工具调用失败:{str(e)}"
        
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







