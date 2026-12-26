"""
全局配置 —— 多模态 K12 人工智能通识课教学助手
竞赛编号：JBGS-2026-02

默认使用离线教学模板。真实模型由本地 .env 或环境变量显式启用。
"""
from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
OUTPUT_DIR = Path(os.getenv("AI_TUTOR_OUTPUT_DIR", str(BASE_DIR / "outputs")))
DATA_DIR = Path(os.getenv("AI_TUTOR_DATA_DIR", str(BASE_DIR / "data")))
USER_PROFILE_DIR = DATA_DIR / "user_profiles"
DOCS_DIR = BASE_DIR / "docs"
STATIC_DIR = BASE_DIR / "static"
TEST_DIR = BASE_DIR / "tests"

for _d in (OUTPUT_DIR, DATA_DIR, USER_PROFILE_DIR, DOCS_DIR, STATIC_DIR, TEST_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# 学段定义（正好对应赛题四学段）＋ 每学段 UI 主题与欢迎语（供前端差异化）
# ---------------------------------------------------------------------------
STAGES = {
    "L1": {"name": "小学低年级", "grades": "1~3年级", "sort": 1,
           "age_hint": "低龄，语音/绘本/游戏为主，短句、直观、趣味",
           "theme": {"bg": "#FFF1E6", "accent": "#FF8C42", "card": "#FFF7EE", "text": "#5b3a1e",
                     "font_size": "large", "voice": True, "emoji": "🧸"},
           "welcome": "小宝贝，欢迎来 AI 小课堂！我是你的大朋友，可以用语音带你听故事、看绘本、玩小游戏。点左上角的小喇叭，我讲给你听～",
           "default_tab": "guide"},
    "L2": {"name": "小学高年级", "grades": "4~6年级", "sort": 2,
           "age_hint": "学龄中段，可引入图形化编程与简单实验",
           "theme": {"bg": "#E3F4FF", "accent": "#2AA0E0", "card": "#EFF8FF", "text": "#123a52",
                     "font_size": "normal", "voice": True, "emoji": "🚀"},
           "welcome": "嗨，欢迎来到 AI 通识课堂！今天想学什么？你可以直接问我问题，也可以跟我玩闯关小游戏，我还准备了有趣的讲解动画。",
           "default_tab": "guide"},
    "L3": {"name": "初中", "grades": "7~9年级", "sort": 3,
           "age_hint": "初中学段，可讲算法思维、Python基础与原理",
           "theme": {"bg": "#E8F5E9", "accent": "#43A047", "card": "#F1FBF2", "text": "#1d3a24",
                     "font_size": "normal", "voice": False, "emoji": "⚙️"},
           "welcome": "同学你好，我是你的 AI 通识课老师。这里可以用对话、动画、编程实践来学 AI，也可以测一测掌握程度。想从哪一章开始？",
           "default_tab": "guide"},
    "L4": {"name": "高中", "grades": "10~12年级", "sort": 4,
           "age_hint": "高中学段，侧重编程实践、算法讲解、项目式学习",
           "theme": {"bg": "#EDE7F6", "accent": "#5E35B1", "card": "#F6F2FC", "text": "#2a1c4a",
                     "font_size": "normal", "voice": False, "emoji": "🎓"},
           "welcome": "欢迎，这里是 K12 AI 通识课（高中版）。我们将更深入地学习算法、神经网络与大模型工程实践，支持编程与项目式学习。开始吧。",
           "default_tab": "guide"},
}
DEFAULT_STAGE = "L2"


# ---------------------------------------------------------------------------
# 大模型调用配置（可插拔，多通道）
# 配置优先级：环境变量 > 内置默认值
# ---------------------------------------------------------------------------
LLM_PROVIDER = os.getenv("AI_TUTOR_PROVIDER", "mock")
LLM_API_KEY = os.getenv("AI_TUTOR_API_KEY", "")
LLM_BASE_URL = os.getenv("AI_TUTOR_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("AI_TUTOR_MODEL", "deepseek-chat")

# DeepSeek（文本：讲解/答疑/出题）—— 对应你的 DeepSeek Key
DEEPSEEK_API_KEY = os.getenv("AI_TUTOR_DEEPSEEK_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("AI_TUTOR_DEEPSEEK_URL", "https://api.deepseek.com/v1")
DEEPSEEK_MODEL = os.getenv("AI_TUTOR_DEEPSEEK_MODEL", "deepseek-chat")

# 通义千问（文本 + 视觉识图）—— 对应你的千问 Key（需自行配置并验证服务）
QWEN_API_KEY = os.getenv("AI_TUTOR_QWEN_KEY", "")
QWEN_BASE_URL = os.getenv("AI_TUTOR_QWEN_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
QWEN_MODEL = os.getenv("AI_TUTOR_QWEN_MODEL", "qwen-plus")
QWEN_VL_MODEL = os.getenv("AI_TUTOR_QWEN_VL_MODEL", "qwen-vl-max")

# Ollama 本地模型（无需 API Key，隐私场景）
OLLAMA_URL = os.getenv("AI_TUTOR_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("AI_TUTOR_OLLAMA_MODEL", "qwen2.5:7b")

# 任一真实模型调用失败时，自动回退到离线模板引擎（保证演示不断）
AUTO_FALLBACK_TO_MOCK = True


# ---------------------------------------------------------------------------
# 服务配置
# ---------------------------------------------------------------------------
HOST = os.getenv("AI_TUTOR_HOST", "127.0.0.1")
PORT = int(os.getenv("AI_TUTOR_PORT", "8500"))
APP_NAME = "K12 AI 通识课教学助手"
APP_VERSION = "1.2.0"


def stage_name(stage: str) -> str:
    return STAGES.get(stage, {}).get("name", stage)
