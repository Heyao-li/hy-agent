"""全局日志：首次真正写日志时才配置 handler

设计要点：
- 导入本模块（以及调用 get_logger）不创建目录、不读 .env，返回的是惰性代理
- 真正输出第一条日志时才配置 "hy_agent" 根日志器
- 控制台 + info 滚动文件 + error 独立文件，三套 handler 只挂在根日志器上
- 各模块 get_logger(__name__) 拿到子日志器，日志向上冒泡到根日志器，
  避免"每个模块各建一套 handler、重复写同一批文件"的问题
"""
import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Any

from colorlog import ColoredFormatter

from ..config.log_settings import get_log_settings

ROOT_LOGGER_NAME = "hy_agent"

# 包含：时间 | 日志级别 | 模块:函数(行号) | 日志内容
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s(%(lineno)d) | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


def _build_console_handler(level: int) -> logging.Handler:
    formatter = ColoredFormatter(
        f"%(log_color)s{LOG_FORMAT}%(reset)s",
        datefmt=DATE_FORMAT,
        log_colors={
            "DEBUG": "cyan",
            "INFO": "green",
            "WARNING": "yellow",
            "ERROR": "red",
            "CRITICAL": "bold_red",
        },
    )
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    handler.setLevel(level)
    return handler


def _build_file_handlers(settings, level: int) -> list[logging.Handler]:
    """info 滚动文件（全量） + error 独立文件（仅 ERROR 及以上）"""
    info_dir = os.path.join(settings.PATH, "info")
    error_dir = os.path.join(settings.PATH, "error")
    os.makedirs(info_dir, exist_ok=True)
    os.makedirs(error_dir, exist_ok=True)

    file_formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    info_file = RotatingFileHandler(
        filename=os.path.join(info_dir, "all.log"),
        maxBytes=settings.MAX_SIZE,
        backupCount=settings.BACKUP_COUNT,
        encoding="utf-8",
    )
    info_file.setFormatter(file_formatter)
    info_file.setLevel(level)

    error_file = RotatingFileHandler(
        filename=os.path.join(error_dir, "error.log"),
        maxBytes=settings.MAX_SIZE,
        backupCount=settings.BACKUP_COUNT,
        encoding="utf-8",
    )
    error_file.setFormatter(file_formatter)
    error_file.setLevel(logging.ERROR)

    return [info_file, error_file]


def _configure_root_logger() -> None:
    """幂等地配置 hy_agent 根日志器（首次写日志时执行）"""
    global _configured
    if _configured:
        return

    settings = get_log_settings()
    level = (settings.LEVEL or "INFO").upper()

    root = logging.getLogger(ROOT_LOGGER_NAME)
    root.setLevel(level)
    root.propagate = False

    handlers: list[logging.Handler] = [_build_console_handler(level)]
    if settings.SAVE_FILE:
        handlers.extend(_build_file_handlers(settings, level))
    for handler in handlers:
        root.addHandler(handler)

    # 过滤第三方库冗余日志（降噪）
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.INFO)

    _configured = True


class _LazyLogger:
    """惰性日志器代理：任何属性访问才真正获取 logging.Logger 并完成配置"""

    __slots__ = ("_name",)

    def __init__(self, name: str):
        self._name = name

    def _target(self) -> logging.Logger:
        _configure_root_logger()
        return logging.getLogger(self._name)

    def __getattr__(self, item: str) -> Any:
        return getattr(self._target(), item)

    def __repr__(self) -> str:
        return f"<LazyLogger {self._name}>"


def get_logger(name: str | None = None) -> Any:
    """获取日志器（惰性）

    Args:
        name: 通常传 __name__；非 hy_agent.* 的名字会自动挂到 hy_agent 命名空间下
    """
    if not name or name == ROOT_LOGGER_NAME:
        return _LazyLogger(ROOT_LOGGER_NAME)
    if not name.startswith(f"{ROOT_LOGGER_NAME}."):
        name = f"{ROOT_LOGGER_NAME}.{name}"
    return _LazyLogger(name)


root_logger = get_logger(ROOT_LOGGER_NAME)
