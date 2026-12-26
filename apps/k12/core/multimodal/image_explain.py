"""
image_explain.py —— ⑤ 识图讲解
学生上传图片，AI 按学段解读。

模式A（真实）：走通义千问视觉模型（qwen-vl），图片以 base64 data URI 传入，
          按学段风格讲解。
模式B（离线兜底）：视觉模型不可用时，用“AI如何看图”的教学式讲解——
          讲清 像素→特征→识别 的过程，并引导提问，保证演示完整。
"""
from __future__ import annotations
import base64
from pathlib import Path

from core import stage_engine


def _image_b64(path: str) -> tuple[str, str]:
    """返回 (base64, mime)。"""
    p = Path(path)
    if not p.exists():
        return "", "image/png"
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".webp": "image/webp"}.get(p.suffix.lower(), "image/png")
    return base64.b64encode(p.read_bytes()).decode("utf-8"), mime


def _basic_stats(path: str) -> dict:
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        w, h = im.size
        small = im.resize((32, 32))
        px = list(small.getdata())
        avg_r = sum(p[0] for p in px) // len(px)
        avg_g = sum(p[1] for p in px) // len(px)
        avg_b = sum(p[2] for p in px) // len(px)
        return {"width": w, "height": h, "avg_rgb": [avg_r, avg_g, avg_b]}
    except Exception:
        return {}


def explain_image(image_path: str, stage: str, llm=None, question: str = "") -> dict:
    prof = stage_engine.stage_profile(stage)
    stats = _basic_stats(image_path)
    b64, mime = _image_b64(image_path)
    # 模式A：千问视觉模型
    if llm is not None and llm.available() and b64:
        sys_p = (f"你是识图讲解老师，为【{prof['name']}】学生讲解图片。"
                 f"请用适合该学段的语言，描述图片内容、识别出的事物，并结合"
                 f"K12 AI 通识知识点（如像素、特征、图像识别）讲解。风格：{prof['style']}")
        user_p = question.strip() if question.strip() else "请讲解这张图片：里面有什么、为什么机器能识别它、这背后是哪些AI知识。"
        try:
            ans = llm.vision_chat(sys_p, user_p, b64, mime)
            if ans and "离线演示模式" not in ans:
                return {"mode": "llm", "stage": stage, "stage_name": prof["name"],
                        "answer": ans, "stats": stats}
        except Exception:
            pass
    # 模式B：离线教学式讲解
    size_desc = f"这是一张 {stats.get('width','?')}×{stats.get('height','?')} 像素的图片。" if stats.get("width") else ""
    avg = stats.get("avg_rgb")
    color_desc = f"整体色调偏{'红暖' if avg[0] > avg[2] else '蓝冷'}色（RGB≈{avg}）。" if avg else ""
    explain = (
        f"（识图讲解·离线模式）我来带你像AI一样‘看’这张图：\n"
        f"{size_desc} 电脑眼中的图片其实是一堆带颜色数字的小格子（像素）。{color_desc}\n"
        f"机器要‘看懂’它，会一步步提取特征——形状、边缘、颜色、纹理——"
        f"再和学过的样本比对，最终判断‘这是什么’。\n"
        f"来，试着告诉我：你觉得这张图里主要是什么？它最明显的特征是什么？"
        f"（接入千问视觉模型后即可获得真正的识图解读。）")
    return {"mode": "offline", "stage": stage, "stage_name": prof["name"],
            "answer": explain, "stats": stats}