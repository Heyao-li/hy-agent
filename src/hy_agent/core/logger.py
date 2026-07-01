import logging
import os
from logging.handlers import RotatingFileHandler
from colorlog import ColoredFormatter
from ..config.log_settings import log_settings

# 1. 创建日志根目录
os.makedirs(f"{log_settings.PATH}/info", exist_ok=True)
os.makedirs(f"{log_settings.PATH}/error", exist_ok=True)

# 2. 日志格式模板
# 包含：时间 | 日志级别 | 模块:函数(行号) | 日志内容
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s(%(lineno)d) | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# 彩色控制台格式（区分不同级别颜色）
COLORED_FORMAT = f"%(log_color)s{LOG_FORMAT}%(reset)s"
color_formatter = ColoredFormatter(
    COLORED_FORMAT,
    datefmt=DATE_FORMAT,
    log_colors={
        "DEBUG": "cyan",
        "INFO": "green",
        "WARNING": "yellow",
        "ERROR": "red",
        "CRITICAL": "bold_red",
    },
)

# 文件日志标准格式（无颜色）
file_formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

def get_logger(name: str = None) -> logging.Logger:
    """全局获取日志实例，每个模块传 __name__ 自动区分来源"""
    logger = logging.getLogger(name)

    # 避免重复添加handler（单例防重复打印）
    if logger.handlers:
        return logger

    # 全局日志级别
    logger.setLevel(log_settings.LEVEL.upper())
    logger.propagate = False  # 阻止日志向上传递重复输出

    # ---------------------- 1. 控制台输出处理器 ----------------------
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(color_formatter)
    console_handler.setLevel(log_settings.LEVEL.upper())
    logger.addHandler(console_handler)

    # ---------------------- 2. 文件日志处理器（开启才创建） ----------------------
    if log_settings.SAVE_FILE:
        # 所有级别日志写入 info 滚动文件
        info_file = RotatingFileHandler(
            filename=f"{log_settings.PATH}/info/all.log",
            maxBytes=log_settings.MAX_SIZE,
            backupCount=log_settings.BACKUP_COUNT,
            encoding="utf-8",
        )
        info_file.setFormatter(file_formatter)
        info_file.setLevel(logging.DEBUG)
        logger.addHandler(info_file)

        # 单独分离 ERROR / CRITICAL 日志，方便排查故障
        error_file = RotatingFileHandler(
            filename=f"{log_settings.PATH}/error/error.log",
            maxBytes=log_settings.MAX_SIZE,
            backupCount=log_settings.BACKUP_COUNT,
            encoding="utf-8",
        )
        error_file.setFormatter(file_formatter)
        error_file.setLevel(logging.ERROR)
        logger.addHandler(error_file)

    # 过滤第三方库冗余日志（降噪）
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.INFO)

    return logger

# 项目全局默认日志实例（根日志）
root_logger = get_logger("hy-agent")