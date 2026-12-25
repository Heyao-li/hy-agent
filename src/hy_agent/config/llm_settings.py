"""LLM 相关配置

注意：配置对象是惰性创建的（get_llm_settings），模块导入阶段不做任何校验，
因此 `import hy_agent` 不要求本地存在 .env；缺少凭据只会在真正创建 LLM 时报错。
"""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMSettings(BaseSettings):
    """OpenAI 兼容接口配置，环境变量统一以 LLM_ 开头"""

    API_KEY: str = Field(default="")
    MODEL_NAME: str = Field(default="")
    BASE_URL: str = Field(default="")
    TIMEOUT: int = Field(default=60)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LLM_",  # 只读取 .env 中 LLM_ 开头的变量
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_llm_settings() -> LLMSettings:
    """获取（缓存的）LLM 配置单例"""
    return LLMSettings()
