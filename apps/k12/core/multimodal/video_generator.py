# -*- coding: utf-8 -*-
"""
video_generator.py —— ② 多模态教学：教学视频（mp4）生成器
命中赛题“多模态教学：教学视频”一条。

技术路线：
  · 每章节×学段，从分学段知识库取内容，构建 4 张 1280×720 幻灯片（PIL 绘制，
    学段主题配色），
  · edge-tts（微软免费 TTS，联网）为每页生成普通话配音（低龄更慢更柔和），
  · imageio-ffmpeg 自带的 ffmpeg 将“单页图 + 配音”合成各段 mp4，再拼接成一支视频。

产物：outputs/教学视频_{章节名}_{学段名}.mp4
已存在则直接复用（保证演示零等待）；生成失败会抛异常，由上层决定是否忽略。
"""
from __future__ import annotations
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import config
from core import stage_engine
from core.knowledge import k12_ai_knowledge as kb

try:
    import edge_tts
except Exception:                       # 未安装：退化为无声视频
    edge_tts = None
try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG = "ffmpeg"                   # 系统 PATH 里的 ffmpeg

def _find_chinese_font():
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/Library/Fonts/Songti.ttc",
    ]
    import os
    extra = os.environ.get("AI_TUTOR_FONT", "")
    if extra and Path(extra).exists():
        return extra
    for c in candidates:
        if Path(c).exists():
            return c
    return None

_FONT_BOLD = _find_chinese_font()
_FONT = _FONT_BOLD

W, H = 1280, 720
VOICE_BY_STAGE = {
    "L1": ("zh-CN-XiaoxiaoNeural", "-20%"),   # 低龄：慢、温柔
    "L2": ("zh-CN-XiaoxiaoNeural", "-10%"),
    "L3": ("zh-CN-XiaoyiNeural", "+0%"),
    "L4": ("zh-CN-YunjianNeural", "+0%"),     # 高中：沉稳男声
}


def _theme(stage: str) -> dict:
    t = config.STAGES.get(stage, config.STAGES["L2"])["theme"]
    return {"bg": t["bg"], "accent": t["accent"], "card": t.get("card", "#ffffff"),
            "text": t["text"], "name": config.stage_name(stage)}


def _wrap(draw, text, font, max_w):
    """按像素宽度对 CJK 文本换行。"""
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if draw.textlength(cur + ch, font=font) > max_w and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def _pillow():
    from PIL import Image, ImageDraw, ImageFont
    return Image, ImageDraw, ImageFont


def _safe_font(ImageFont, size):
    if _FONT_BOLD:
        try:
            return ImageFont.truetype(_FONT_BOLD, size)
        except Exception:
            pass
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except Exception:
        return ImageFont.load_default()

def _make_slide(stage, title, body, out: Path, note="", kind="content"):
    """绘制一张 1280×720 幻灯片。"""
    Image, ImageDraw, ImageFont = _pillow()
    th = _theme(stage)
    im = Image.new("RGB", (W, H), th["bg"])
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 14], fill=th["accent"])
    f_title = _safe_font(ImageFont, 52)
    f_body = _safe_font(ImageFont, 34)
    f_note = _safe_font(ImageFont, 26)
    f_foot = _safe_font(ImageFont, 22)

    # 标题
    d.text((60, 46), title, font=f_title, fill=th["accent"])

    # 主体内容（卡片背景）
    body_lines = []
    for para in body.split("\n"):
        body_lines += _wrap(d, para, f_body, W - 150)
    cy = 170
    line_h = 52
    max_lines = 7
    shown = body_lines[:max_lines]
    for ln in shown:
        d.rounded_rectangle([48, cy - 6, W - 48, cy + line_h + 2], radius=14,
                            fill=th["card"])
        d.text((72, cy), ln, font=f_body, fill=th["text"])
        cy += line_h + 14
    # 底部
    d.text((60, H - 58), f"K12 AI 通识课 · {th['name']}",
           font=f_foot, fill=th["text"])
    if note:
        d.text((60, H - 92), note, font=f_note, fill=th["accent"])
    im.save(str(out))
    return out


async def _tts(text, stage, out: Path):
    """edge-tts 合成普通话配音。失败抛异常。"""
    if edge_tts is None:
        raise RuntimeError("edge_tts 未安装")
    voice, rate = VOICE_BY_STAGE.get(stage, ("zh-CN-XiaoxiaoNeural", "+0%"))
    comm = edge_tts.Communicate(text, voice, rate=rate)
    await comm.save(str(out))
    return out


def _run(cmd: list[str], cwd: Path):
    subprocess.run(cmd, cwd=str(cwd), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _silent_wav(sec, out: Path):
    _run([FFMPEG, "-y", "-f", "lavfi", "-i",
          f"anullsrc=r=24000:cl=mono", "-t", str(sec), str(out)], out.parent)


def generate_video(module_id: str, stage: str, out_dir=None, textbook_id: str | None = None) -> dict:
    """生成（或复用）某章节某学段的教学视频 mp4。返回 {"path", "filename", "type", ...}。"""
    out_dir = out_dir or config.OUTPUT_DIR
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    m = kb.get_module(module_id)
    if not m:
        raise ValueError(f"未知模块 {module_id}")
    prof = stage_engine.stage_profile(stage)
    sc = kb.get_stage_content(module_id, stage, textbook_id) or {}
    fname = f"教学视频_{m['title']}_{prof['name']}.mp4"
    final = out_dir / fname
    if final.exists() and final.stat().st_size > 20000:
        return {"type": "video", "path": str(final), "filename": final.name,
                "module_id": module_id, "stage": stage}

    expl = stage_engine.explain(module_id, stage)      # 离线、分学段内容
    quiz = sc.get("quiz", {})
    recap = (f"今天我们学习了「{m['title']}」。{m['summary']} "
             f"{('小挑战：' + quiz.get('question','')) if quiz.get('question') else ''}")
    slides = [
        {"title": m["title"], "body": m["summary"],
         "note": f"{prof['name']} · 难度 {'★' * int(sc.get('难度',1))}",
         "kind": "cover", "narration": f"同学们好，欢迎来到 K12 AI 通识课。"
                                        f"今天我们一起学习「{m['title']}」。{m['summary']}"},
        {"title": "核心内容", "body": expl["讲解"], "note": "一起来听、一起来想",
         "kind": "content", "narration": expl["讲解"]},
        {"title": "生活里的例子", "body": expl["示例"], "note": "看看 AI 在身边怎么用",
         "kind": "example", "narration": "举个例子。" + expl["示例"]},
        {"title": "小结 · 来闯关", "body": recap, "note": "学完这一课，去玩个小游戏巩固吧",
         "kind": "recap", "narration": recap},
    ]

    tmp = out_dir / f"_vid_tmp_{module_id}_{stage}"
    tmp.mkdir(parents=True, exist_ok=True)
    segs = []
    audio_ok = True
    for i, s in enumerate(slides):
        png = tmp / f"s{i}.png"
        _make_slide(stage, s["title"], s["body"], png, s.get("note", ""), s["kind"])
        wav = tmp / f"s{i}.wav"
        try:
            if i == 0:
                asyncio.run(_tts(s["narration"], stage, wav))
            else:
                _run_sync_tts(s["narration"], stage, wav)
        except Exception:
            audio_ok = False
            break
        seg = tmp / f"s{i}.mp4"
        _run([FFMPEG, "-y", "-loop", "1", "-i", str(png), "-i", str(wav),
              "-vf", "scale=1280:720,fps=24", "-c:v", "libx264", "-tune", "stillimage",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest", str(seg)],
             tmp)
        segs.append(seg)
    if not audio_ok or not segs:
        segs = []
        for i, s in enumerate(slides):
            png = tmp / f"s{i}.png"
            _make_slide(stage, s["title"], s["body"], png, s.get("note", ""), s["kind"])
            wav = tmp / f"sil{i}.wav"
            _silent_wav(6, wav)
            seg = tmp / f"s{i}.mp4"
            _run([FFMPEG, "-y", "-loop", "1", "-i", str(png), "-i", str(wav),
                  "-vf", "scale=1280:720,fps=24", "-c:v", "libx264", "-tune", "stillimage",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-shortest", str(seg)],
                 tmp)
            segs.append(seg)

    concat = tmp / "list.txt"
    concat.write_text("".join(f"file '{s.name}'\n" for s in segs), encoding="utf-8")
    if final.exists():
        final.unlink()
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
          "-c", "copy", str(final)], tmp)
    for p in tmp.iterdir():
        try:
            p.unlink()
        except Exception:
            pass
    return {"type": "video", "path": str(final), "filename": final.name,
            "module_id": module_id, "stage": stage}


def _run_sync_tts(text, stage, out):
    asyncio.run(_tts(text, stage, out))


def pregen_all(stages=("L1", "L2", "L3", "L4")):
    """批量预生成全部章节视频。返回成功/失败清单。"""
    ok, fail = [], []
    for stage in stages:
        for m in kb.list_modules(stage):
            try:
                p = generate_video(m["module_id"], stage)
                ok.append(p.name)
            except Exception as e:
                fail.append((m["module_id"], stage, str(e)[:120]))
    return ok, fail


if __name__ == "__main__":
    # 用法：python -m core.multimodal.video_generator [module_id] [stage]
    import sys
    if len(sys.argv) >= 3:
        p = generate_video(sys.argv[1], sys.argv[2])
        print("OK", p)
    else:
        ok, fail = pregen_all()
        print("成功", len(ok), "失败", len(fail))
        for f in fail[:20]:
            print("FAIL", f)