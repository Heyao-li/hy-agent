"""日志相关配置

与 LLM 配置一样惰性创建：导入阶段不读 .env、不创建目录。
"""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogSettings(BaseSettings):
    LEVEL: str = Field(default="INFO")
    SAVE_FILE: bool = Field(default=True)
    PATH: str = Field(default="./logs")
    MAX_SIZE: int = Field(default=10 * 1024 * 1024)
    BACKUP_COUNT: int = Field(default=5)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LOG_",  # 只读取 .env 中 LOG_ 开头的变量
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_log_settings() -> LogSettings:
    """获取（缓存的）日志配置单例"""
    return LogSettings()
