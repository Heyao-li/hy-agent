from typing import Optional
import json
from openai import AsyncOpenAI
# 导入统一配置（惰性读取，缺少 .env 时不影响 import）
from ..config.llm_settings import get_llm_settings
from .logger import get_logger

logger = get_logger(__name__)


class LLM:
    """
    兼容OpenAI接口标准的大模型异步客户端
    """
    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[int] = None
    ):
        # 优先级：手动传入参数 > 环境配置settings
        settings = get_llm_settings()
        self.model = model or settings.MODEL_NAME
        self.api_key = api_key or settings.API_KEY
        base_url = base_url or settings.BASE_URL
        self.timeout = timeout or settings.TIMEOUT

        # 必填参数强校验（注意 base_url 为空时不能 str(None) 后参与判断）
        if not all([self.model, self.api_key, base_url]):
            raise ValueError(
                "模型名称、API密钥、服务地址必须手动传入或在.env配置文件中定义！"
                "（LLM_MODEL_NAME / LLM_API_KEY / LLM_BASE_URL）"
            )
        self.base_url = str(base_url)

        # 初始化异步客户端
        self.client = AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout
        )
        logger.debug(f"LLM客户端初始化完成，默认模型：{self.model}")


    async def chat(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        temperature: float = 0.0,
        max_tokens: int = 8192
    ) -> Optional[dict]:
        """OpenAI 原生 function calling，非流式一次返回

        Args:
            messages: 对话消息列表
            tools: OpenAI function calling 的 tools schema 列表

        Returns:
            dict: {"content", "tool_calls", "message", "finish_reason"}
            tool_calls 为 None 或 [{"id", "name", "arguments"}]，arguments 已解析为 dict
        """
        logger.debug(
            f"发起原生工具调用 | 模型:{self.model} | temp:{temperature} | tools数量:{len(tools) if tools else 0}"
        )
        try:
            kwargs = dict(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_completion_tokens=max_tokens,
                stream=False
            )
            if tools:
                kwargs["tools"] = tools

            response = await self.client.chat.completions.create(**kwargs)
            usage = response.usage
            logger.info(
                f"原生调用成功 | 输入token:{usage.prompt_tokens} 输出token:{usage.completion_tokens}"
            )
            message = response.choices[0].message
            content = message.content

            tool_calls = None
            if message.tool_calls:
                tool_calls = []
                for tc in message.tool_calls:
                    arguments = {}
                    if tc.function.arguments:
                        try:
                            arguments = json.loads(tc.function.arguments)
                        except json.JSONDecodeError:
                            logger.warning(
                                f"工具 {tc.function.name} 的 arguments 解析失败: {tc.function.arguments}"
                            )
                            arguments = {}
                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "arguments": arguments,
                    })

            return {
                "content": content,
                "tool_calls": tool_calls,
                "message": message.model_dump(mode="json"),
                "finish_reason": response.choices[0].finish_reason,
                # usage 必须回传：运行时靠它累计成本，评测靠它算每题花多少钱
                "usage": {
                    "prompt_tokens": usage.prompt_tokens,
                    "completion_tokens": usage.completion_tokens,
                    "total_tokens": usage.total_tokens,
                },
            }

        except Exception as e:
            logger.error(f"原生工具调用模型异常: {str(e)}", exc_info=True)
            return None