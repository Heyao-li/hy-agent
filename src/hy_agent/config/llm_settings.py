from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, HttpUrl

class LLMSettings(BaseSettings):
    API_KEY: str = Field(...)
    MODEL_NAME: str = Field(...)
    BASE_URL: HttpUrl | None = Field(None)
    TIMEOUT: int = Field(60)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LLM_",  # 只读取.env中 LLM_ 开头的变量
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore"

    )

llm_settings = LLMSettings()