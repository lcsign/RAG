# 配置文件，所有常量、目录初始化、logger都在这里
from pathlib import Path
import logging
from logging.handlers import RotatingFileHandler

# ===== 新增：读取环境变量 =====
from dotenv import load_dotenv
import os

load_dotenv()

# 目录和文件路径
BASE_DIR = Path("kb_data")
CHROMA_BASE_DIR = "chroma_data"
LOGS_DIR = Path("logs")
UPLOADS_DIR = Path("uploads")
KB_INDEX_FILE = Path("kb_index.json")

# ===== SiliconFlow embedding =====
SILICONFLOW_API_KEY = os.getenv("SILICONFLOW_API_KEY", "")
EMBEDDING_MODEL = "BAAI/bge-m3"
EMBEDDING_URL = "https://api.siliconflow.cn/v1/embeddings"

# ===== DeepSeek =====
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"

# 对话历史最大轮数
MAX_HISTORY_TURNS = 6

# 启动时创建必要目录
for _dir in [BASE_DIR, LOGS_DIR, UPLOADS_DIR, Path(CHROMA_BASE_DIR)]:
    _dir.mkdir(exist_ok=True)


# logger 初始化
def setup_logger(name: str, log_file: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    handler = RotatingFileHandler(
        LOGS_DIR / log_file, maxBytes=10 * 1024 * 1024, backupCount=5
    )
    handler.setFormatter(logging.Formatter(
        '[%(asctime)s] %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S'
    ))
    logger.addHandler(handler)
    return logger

chunking_logger = setup_logger('chunking', 'chunking.log')
ops_logger = setup_logger('operations', 'operations.log')