"""
图片生成工具 — 使用阿里云百炼 wan2.7-image-pro 模型
配置：settings.py 中的 IMAGE_API_KEY, IMAGE_MODEL
"""
import os
import urllib.request
from django.conf import settings
from dashscope.aigc.image_generation import ImageGeneration


def generate_image(prompt, size="1024*1024", n=1, watermark=False):
    """
    调用百炼图片生成 API

    参数:
        prompt: 图片描述文本
        size: 图片尺寸，如 "1024*1024", "720*1280"
        n: 生成数量
        watermark: 是否添加水印

    返回:
        成功: {"ok": True, "image_path": "xxx.png", "url": "..."}
        失败: {"ok": False, "error": "..."}
    """
    api_key = getattr(settings, 'IMAGE_API_KEY', '') or os.environ.get('IMAGE_API_KEY', '')
    model = getattr(settings, 'IMAGE_MODEL', 'wan2.7-image-pro')

    if not api_key:
        return {"ok": False, "error": "IMAGE_API_KEY 未配置"}

    response = ImageGeneration.call(
        model=model,
        api_key=api_key,
        messages=[{
            "role": "user",
            "content": [{"text": prompt}]
        }],
        size=size,
        n=n,
        watermark=watermark
    )

    if response.status_code == 200:
        for choice in response.output.choices:
            for content in choice["message"]["content"]:
                if content.get("type") == "image":
                    image_url = content["image"]
                    # 保存到 media 目录
                    save_dir = os.path.join(settings.MEDIA_ROOT, 'generated')
                    os.makedirs(save_dir, exist_ok=True)
                    filename = f"ai_image_{os.urandom(4).hex()}.png"
                    save_path = os.path.join(save_dir, filename)
                    urllib.request.urlretrieve(image_url, save_path)
                    return {
                        "ok": True,
                        "image_path": save_path,
                        "url": f"{settings.MEDIA_URL}generated/{filename}"
                    }
        return {"ok": False, "error": "响应中未找到图片"}
    else:
        return {"ok": False, "error": f"图片生成失败 ({response.code}): {response.message}"}
