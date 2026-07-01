from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class LogSettings(BaseSettings):
    LEVEL: str = Field(default="INFO")
    SAVE_FILE: bool = Field(default=True)
    PATH: str = Field(default="./logs")
    MAX_SIZE: int = Field(default=10 * 1024 * 1024)
    BACKUP_COUNT: int = Field(default=5)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LOG_",  # 只读取.env中 LOG_ 开头的变量
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore"
    )

log_settings = LogSettings()