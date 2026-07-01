from typing import AsyncGenerator, Optional
from openai import AsyncOpenAI
# 导入统一配置
from ..config.llm_settings import llm_settings
from .logger import get_logger

# 全局读取配置单例
logger = get_logger(__name__)


class LLM:
    """
    兼容OpenAI接口标准的大模型异步客户端
    支持流式/非流式两种输出模式
    """
    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[int] = None
    ):
        # 优先级：手动传入参数 > 环境配置settings
        self.model = model or llm_settings.MODEL_NAME
        self.api_key = api_key or llm_settings.API_KEY
        self.base_url = base_url or str(llm_settings.BASE_URL)
        self.timeout = timeout or llm_settings.TIMEOUT

        # 必填参数强校验
        if not all([self.model, self.api_key, self.base_url]):
            raise ValueError("模型名称、API密钥、服务地址必须手动传入或在.env配置文件中定义！")

        # 初始化异步客户端
        self.client = AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout
        )
        logger.debug(f"LLM客户端初始化完成，默认模型：{self.model}")

    async def thinking(
        self,
        messages: list[dict],
        temperature: float = 0.0,
        max_tokens: int = 8192
    ) -> Optional[str]:
        """非流式一次性完整返回结果"""
        logger.debug(
            f"发起非流式调用 | 模型:{self.model} | temp:{temperature} | max_completion_tokens:{max_tokens}"
        )
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_completion_tokens=max_tokens, 
                stream=False
            )
            # 打印token消耗，用于监控计费
            usage = response.usage
            logger.info(
                f"非流式调用成功 | 输入token:{usage.prompt_tokens} 输出token:{usage.completion_tokens}"
            )
            content = response.choices[0].message.content
            return content

        except Exception as e:
            # 增加exc_info打印完整堆栈
            logger.error(f"非流式调用模型异常: {str(e)}", exc_info=True)
            return None

    async def stream_thinking(
        self,
        messages: list[dict],
        temperature: float = 0.0,
        max_tokens: int = 8192
    ) -> AsyncGenerator[str, None]:
        """
        异步流式生成器，逐块yield文本分片
        """
        logger.debug(
            f"发起流式调用 | 模型:{self.model} | temp:{temperature} | max_completion_tokens:{max_tokens}"
        )
        full_content = ""
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_completion_tokens=max_tokens,
                stream=True,
                stream_options={"include_usage": True}
            )

            async for chunk in response:
                # 尾部chunk携带usage，无choices，直接跳过
                if not chunk.choices:
                    # 捕获末尾token消耗日志
                    if chunk.usage:
                        usage = chunk.usage
                        logger.info(
                            f"流式调用完成 | 输入token:{usage.prompt_tokens} 输出token:{usage.completion_tokens} 总输出字符:{len(full_content)}"
                        )
                    continue
                content = chunk.choices[0].delta.content
                if content is not None:
                    full_content += content
                    yield content
                        
            # 生成器正常结束，空return，不带任何值
            return 
        except Exception as e:
            logger.error(f"流式调用模型异常: {str(e)}", exc_info=True)
            # 异常分支只写空return，禁止return None / return 字符串
            return