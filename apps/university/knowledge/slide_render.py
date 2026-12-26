"""教学视频幻灯片渲染 — 干净清爽风格，无白色背景块"""
import os
import math
import re
from PIL import Image, ImageDraw, ImageFont, ImageFilter

_SLIDE_SIZE = (1280, 720)

# 字体候选
_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\Deng.ttf",
    r"/System/Library/Fonts/PingFang.ttc",
    r"/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

# 清爽配色
COLOR_BG_TOP = (255, 248, 242)
COLOR_BG_BOTTOM = (255, 225, 210)
COLOR_ACCENT = (255, 140, 80)
COLOR_TITLE = (40, 40, 60)
COLOR_TEXT = (50, 50, 70)
COLOR_TEXT_LIGHT = (100, 100, 120)
COLOR_DOT = (200, 185, 210)
COLOR_SHADOW = (255, 255, 255, 180)

EMOJI_COLORS = {
    '🎯': (255, 140, 80),
    '💡': (255, 180, 60),
    '📖': (80, 180, 255),
    '💬': (255, 120, 150),
    '⚠️': (255, 80, 80),
    '📝': (160, 130, 255),
    '🤔': (255, 140, 80),
    '🧠': (80, 200, 255),
    '✏️': (160, 130, 255),
    '🔑': (255, 180, 60),
    '📌': (150, 150, 170),
}


def _load_font(size, bold=False):
    for path in _FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(draw, text, font, max_width):
    """按像素宽度折行"""
    if not text:
        return []
    lines = []
    current = ""
    for ch in text:
        test = current + ch
        try:
            w = draw.textlength(test, font=font)
        except Exception:
            w = len(test) * (font.size * 0.6)
        if w > max_width and current:
            lines.append(current)
            current = ch
        else:
            current = test
    if current:
        lines.append(current)
    return lines


def _draw_text(draw, pos, text, font, fill, shadow=True):
    """绘制文字，可选阴影提升可读性"""
    x, y = pos
    if shadow:
        # 半透明白色阴影（文字背后的光晕）
        draw.text((x + 1, y + 1), text, font=font, fill=(255, 255, 255, 180))
        draw.text((x - 1, y - 1), text, font=font, fill=(255, 255, 255, 180))
    draw.text((x, y), text, font=font, fill=fill)


def _create_gradient_background(w, h):
    """生成渐变背景"""
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        r = int(COLOR_BG_TOP[0] + (COLOR_BG_BOTTOM[0] - COLOR_BG_TOP[0]) * t)
        g = int(COLOR_BG_TOP[1] + (COLOR_BG_BOTTOM[1] - COLOR_BG_TOP[1]) * t)
        b = int(COLOR_BG_TOP[2] + (COLOR_BG_BOTTOM[2] - COLOR_BG_TOP[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    # 柔和光晕
    for cx_ratio, cy_ratio, color, radius in [
        (0.3, 0.4, (255, 200, 150), 350),
        (0.7, 0.6, (255, 180, 200), 300),
        (0.5, 0.8, (200, 220, 255), 250),
    ]:
        cx = int(w * cx_ratio)
        cy = int(h * cy_ratio)
        for y in range(max(0, cy - radius), min(h, cy + radius)):
            dy = y - cy
            max_dx = int(math.sqrt(max(0, radius * radius - dy * dy)))
            for x in range(max(0, cx - max_dx), min(w, cx + max_dx)):
                dx = x - cx
                dist = math.sqrt(dx * dx + dy * dy)
                alpha = int(25 * (1 - dist / radius))
                draw.point((x, y), fill=(
                    min(255, color[0] + alpha),
                    min(255, color[1] + alpha),
                    min(255, color[2] + alpha)
                ))
    return img


def render_slide(title, points, narration="", bg_path=None, out_dir=None):
    """
    渲染单张幻灯片 — 无白色背景块，干净清爽
    """
    w, h = _SLIDE_SIZE
    MARGIN_LEFT = 80
    MARGIN_RIGHT = 80
    MARGIN_TOP = 70
    MARGIN_BOTTOM = 60
    CONTENT_WIDTH = w - MARGIN_LEFT - MARGIN_RIGHT

    # ----- 1. 背景 -----
    if bg_path and os.path.exists(bg_path):
        try:
            img = Image.open(bg_path).convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
            img = img.filter(ImageFilter.GaussianBlur(3))
            overlay = Image.new("RGB", (w, h), (255, 248, 240))
            img = Image.blend(img, overlay, 0.3)
        except Exception:
            img = _create_gradient_background(w, h)
    else:
        img = _create_gradient_background(w, h)

    draw = ImageDraw.Draw(img)
    y = MARGIN_TOP

    font_title = _load_font(50, bold=True)
    font_heading = _load_font(30, bold=True)
    font_body = _load_font(26)
    font_small = _load_font(20)

    # ----- 2. 左侧装饰条 -----
    draw.rectangle([MARGIN_LEFT - 12, MARGIN_TOP, MARGIN_LEFT - 4, h - MARGIN_BOTTOM], fill=COLOR_ACCENT)

    # ----- 3. 标题（带下划线装饰） -----
    title_text = (title or "").strip()
    if title_text:
        title_lines = _wrap_text(draw, title_text, font_title, CONTENT_WIDTH)
        for idx, line in enumerate(title_lines):
            _draw_text(draw, (MARGIN_LEFT, y + idx * 58), line, font_title, COLOR_TITLE, shadow=True)
        y += len(title_lines) * 58 + 12
        # 标题下划线
        draw.rectangle([MARGIN_LEFT, y - 4, MARGIN_LEFT + 280, y], fill=COLOR_ACCENT)
        y += 30

    # ----- 4. 内容解析 -----
    body = [str(p).strip() for p in (points or []) if str(p).strip()]
    if not body and narration:
        sentences = re.split(r'[。！？\n]', narration)
        body = [s.strip() for s in sentences if len(s.strip()) > 15][:5]
        if body:
            body = [f"📖 {s}" for s in body]

    # 按 emoji 分组
    grouped = {}
    for line in body:
        if not line:
            continue
        emoji = ""
        for key in EMOJI_COLORS.keys():
            if line.startswith(key):
                emoji = key
                break
        group_key = emoji if emoji else '📌'
        if group_key not in grouped:
            grouped[group_key] = []
        grouped[group_key].append(line)

    # 排序
    order = ['🎯', '💡', '📖', '🤔', '💬', '⚠️', '🧠', '✏️', '📝', '🔑', '📌']
    rendered = []
    for key in order:
        if key in grouped:
            rendered.append((key, grouped[key]))
    for key, lines in grouped.items():
        if key not in order:
            rendered.append((key, lines))

    # ----- 5. 渲染内容（无白色背景块） -----
    for group_key, lines in rendered:
        if y > h - MARGIN_BOTTOM - 60:
            break

        accent = EMOJI_COLORS.get(group_key, (150, 150, 170))
        first = lines[0] if lines else ""

        # 提取分组标题
        group_title = ""
        for key in EMOJI_COLORS.keys():
            if first.startswith(key):
                group_title = first[len(key):].strip()
                break
        if not group_title:
            group_title = first
        if len(group_title) > 45:
            group_title = group_title[:42] + "..."

        # 分组标题：小圆点 + 文字（无背景框）
        dot_r = 7
        draw.ellipse([MARGIN_LEFT, y + 5, MARGIN_LEFT + dot_r * 2, y + 5 + dot_r * 2], fill=accent)
        _draw_text(draw, (MARGIN_LEFT + dot_r * 2 + 14, y), group_title, font_heading, COLOR_TITLE, shadow=True)
        y += 40

        # 分组标题下微装饰线
        draw.rectangle([MARGIN_LEFT + dot_r * 2 + 14, y - 4, MARGIN_LEFT + dot_r * 2 + 14 + 100, y - 2], fill=accent, width=1)
        y += 8

        # 要点（无白色背景框）
        for idx, line in enumerate(lines[1:], 1):
            if y > h - MARGIN_BOTTOM - 36:
                break
            clean = line
            for key in EMOJI_COLORS.keys():
                if clean.startswith(key):
                    clean = clean[len(key):].strip()
                    break
            if len(clean) > 65:
                clean = clean[:62] + "..."

            # 序号圆点（更小更精致）
            dot_small = 4
            draw.ellipse([MARGIN_LEFT + 8, y + 10, MARGIN_LEFT + 8 + dot_small * 2, y + 10 + dot_small * 2],
                         fill=COLOR_DOT)
            _draw_text(draw, (MARGIN_LEFT + 8 + dot_small * 2 + 12, y),
                       f"{idx}. {clean}", font_body, COLOR_TEXT, shadow=True)
            y += 34

        y += 6

    # ----- 6. 页码 -----
    total_slides = len(rendered) or 1
    page_text = f"📄 {total_slides} / {total_slides}"
    draw.text((w - MARGIN_RIGHT - 120, h - MARGIN_BOTTOM + 8), page_text, font=font_small,
              fill=(160, 150, 170))

    # ----- 7. 底部装饰线 -----
    draw.rectangle([MARGIN_LEFT, h - MARGIN_BOTTOM + 4, w - MARGIN_RIGHT, h - MARGIN_BOTTOM + 6],
                   fill=(220, 210, 220))

    # ----- 8. 保存 -----
    out_dir = out_dir or ""
    os.makedirs(out_dir, exist_ok=True)
    filename = f"slide_{os.urandom(4).hex()}.png"
    out_path = os.path.join(out_dir, filename)
    img.save(out_path, "PNG", quality=92)
    return out_path