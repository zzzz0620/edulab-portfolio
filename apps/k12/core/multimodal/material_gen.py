"""
material_gen.py —— ② 多模态教学材料生成
根据主题与学段，直接生成：
  - 教学 PPT（.pptx，python-pptx）
  - 教学 Word 讲义（.docx，python-docx）
  - 教学视频分镜脚本（结构化 storyboard，可交给文生视频/图生视频模型出片）

未安装 pptx/docx 依赖时自动降级为 Markdown 讲义，保证流程可演示。
"""
from __future__ import annotations
import json
from pathlib import Path

import config
from core.knowledge import k12_ai_knowledge as kb
from core import stage_engine


def _stage_slides(module_id: str, stage: str, textbook_id: str | None = None) -> list[dict]:
    """为该学段构造一页页的教学内容（标题/正文/要点）。每页更丰满、带图标。"""
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage, textbook_id)
    prof = stage_engine.stage_profile(stage)
    title = m["title"]
    icon = m.get("icon", "🤖")
    points = m.get("points", [])
    slides = [
        {"title": title, "body": m["summary"], "icon": icon,
         "bullet": ["适用学段：" + prof["name"],
                    "难度：" + "★" * content["难度"],
                    "前置：" + ("、".join(kb.get_module(p)["title"] for p in m["prereq"]) or "无")]},
        {"title": "这节课要学什么", "body": f"我们一起认识「{title}」的几个知识点：", "icon": "🎯",
         "bullet": points or ["跟着导学老师一步步来"]},
        {"title": "核心讲解", "body": content["讲解"], "icon": "📖",
         "bullet": ["互动方式：" + "、".join(content["互动"])]},
        {"title": "生活示例", "body": content["示例"], "icon": "🌟",
         "bullet": ["动动脑：你能再举一个身边的例子吗？",
                    "关键词：" + "、".join(m["keywords"][:4])]},
        {"title": "随堂小练", "body": content["quiz"]["question"], "icon": "✏️",
         "bullet": content["quiz"].get("options", []) or []},
        {"title": "本节小结", "body": f"我们已经学会了「{title}」的核心知识！", "icon": "🎉",
         "bullet": ["下一步可以进入练习或实践环节。"]},
    ]
    return slides


_STAGE_COLOR = {
    "L1": ("FF8C42", "FFF1E6"), "L2": ("2AA0E0", "E3F4FF"),
    "L3": ("43A047", "E8F5E9"), "L4": ("5E35B1", "EDE7F6"),
}


def generate_ppt(module_id: str, stage: str, out_dir=None,
                 textbook_id: str | None = None) -> dict:
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage, textbook_id) or {}
    prof = stage_engine.stage_profile(stage)
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    slides = _stage_slides(module_id, stage, textbook_id)
    filename = f"教学PPT_{m['title']}_{prof['name']}.pptx"
    path = out_dir / filename
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.enum.shapes import MSO_SHAPE
        accent_hex, bg_hex = _STAGE_COLOR.get(stage, ("2563EB", "EFF6FF"))
        accent = RGBColor.from_string(accent_hex)
        bg = RGBColor.from_string(bg_hex)
        white = RGBColor(0xFF, 0xFF, 0xFF)
        dark = RGBColor(0x1F, 0x29, 0x37)
        soft = RGBColor.from_string("FFFFFF")
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank = prs.slide_layouts[6]

        def rect(s, l, t, w, h, c):
            sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(l), Inches(t), Inches(w), Inches(h))
            sh.fill.solid(); sh.fill.fore_color.rgb = c
            sh.line.fill.background(); sh.shadow.inherit = False
            return sh

        def txt(s, l, t, w, h, text, size, color, bold=True, align=PP_ALIGN.LEFT):
            tb = s.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
            tf = tb.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]; p.text = text; p.alignment = align
            p.font.size = Pt(size); p.font.color.rgb = color; p.font.bold = bold
            return tb

        # 封面
        s = prs.slides.add_slide(blank)
        rect(s, 0, 0, 13.333, 7.5, accent)
        rect(s, 0, 5.9, 13.333, 1.6, RGBColor.from_string("00000033"))
        txt(s, 1.2, 1.9, 10.9, 1.5, slides[0]["title"], 46, white, True, PP_ALIGN.CENTER)
        txt(s, 1.2, 3.6, 10.9, 0.6, prof["name"] + " · AI 通识课堂", 20,
            RGBColor(0xFF, 0xF3, 0xE0), False, PP_ALIGN.CENTER)
        txt(s, 2.5, 4.5, 8.3, 1.2, m["summary"], 17, white, False, PP_ALIGN.CENTER)
        txt(s, 1.2, 6.2, 10.9, 0.8, "导学老师 · 7×24 在线", 14, white, False, PP_ALIGN.CENTER)

        # 图解辅助：难度阶梯 + 主题流程/卡片示意，让每页不再是纯文字
        def diagram(s, kind, diff_level):
            """在页脚画：左=难度阶梯，右=主题示意图（流程/卡片/进度）。"""
            # 难度阶梯（1~5 级）
            txt(s, 0.7, 5.02, 3.0, 0.3, "难度梯度", 12, accent, True)
            for k in range(1, 6):
                c = accent if k <= diff_level else RGBColor.from_string("D7E3F1")
                sh = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.7 + (k - 1) * 0.42),
                                        Inches(5.42), Inches(0.3), Inches(0.3))
                sh.fill.solid(); sh.fill.fore_color.rgb = c
                sh.line.fill.background(); sh.shadow.inherit = False
            # 右侧示意图
            if kind == "flow":      # 数据 → 算法 → 能力
                boxes = [("数据", "Data"), ("算法", "Model"), ("能力", "Ability")]
                x0, y0, w, hh = 4.0, 5.25, 1.55, 0.72
                for i, (a, b) in enumerate(boxes):
                    bx = x0 + i * (w + 0.42)
                    sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                            Inches(bx), Inches(y0), Inches(w), Inches(hh))
                    sh.fill.solid(); sh.fill.fore_color.rgb = accent if i == 1 else RGBColor.from_string("EAF0FF")
                    sh.line.color.rgb = accent; sh.line.width = Pt(1); sh.shadow.inherit = False
                    tf = sh.text_frame; tf.word_wrap = True
                    p = tf.paragraphs[0]; p.text = a; p.alignment = PP_ALIGN.CENTER
                    p.font.size = Pt(14); p.font.color.rgb = white if i == 1 else dark; p.font.bold = True
                    if i < 2:
                        ar = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x0 + w + 0.05),
                                                Inches(y0 + 0.18), Inches(0.32), Inches(0.36))
                        ar.fill.solid(); ar.fill.fore_color.rgb = accent
                        ar.line.fill.background(); ar.shadow.inherit = False
                txt(s, x0 + w + 0.05 + 0.32, y0 + 0.2, 2.0, 0.4, "让机器学会", 12, accent, True)
            elif kind == "cards":   # 示例卡片
                cards = [("👀", "看"), ("👂", "听"), ("✍️", "写")]
                x0, y0, w, hh = 4.0, 5.25, 1.5, 0.72
                for i, (e, t) in enumerate(cards):
                    bx = x0 + i * (w + 0.35)
                    sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                            Inches(bx), Inches(y0), Inches(w), Inches(hh))
                    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor.from_string("FFF4E3" if i else "EAF0FF")
                    sh.line.color.rgb = accent; sh.line.width = Pt(1); sh.shadow.inherit = False
                    tf = sh.text_frame; p = tf.paragraphs[0]
                    p.text = e + " " + t; p.alignment = PP_ALIGN.CENTER
                    p.font.size = Pt(14); p.font.color.rgb = dark; p.font.bold = True
                txt(s, x0 + 3 * (w + 0.35) - 0.4, y0 + 0.2, 2.4, 0.4, "AI 都能做", 12, accent, True)
            elif kind == "progress":  # 完成度进度条
                txt(s, 4.0, 5.3, 3.0, 0.4, "本课进度 100%", 13, accent, True)
                sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(4.0), Inches(5.62),
                                        Inches(5.2), Inches(0.34))
                sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor.from_string("EAF0FF")
                sh.line.fill.background(); sh.shadow.inherit = False
                sh2 = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(4.0), Inches(5.62),
                                         Inches(5.2), Inches(0.34))
                sh2.fill.solid(); sh2.fill.fore_color.rgb = accent
                sh2.line.fill.background(); sh2.shadow.inherit = False
            elif kind == "steps":    # 学习闭环
                steps = [("导学", "🧭"), ("伴学", "💬"), ("诊断", "📝"), ("实践", "🛠️")]
                x0, y0, w, hh = 4.0, 5.25, 1.3, 0.72
                for i, (a, e) in enumerate(steps):
                    bx = x0 + i * (w + 0.22)
                    sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                            Inches(bx), Inches(y0), Inches(w), Inches(hh))
                    sh.fill.solid(); sh.fill.fore_color.rgb = accent if i == 0 else RGBColor.from_string("EAF0FF")
                    sh.line.color.rgb = accent; sh.line.width = Pt(1); sh.shadow.inherit = False
                    tf = sh.text_frame; p = tf.paragraphs[0]
                    p.text = e + " " + a; p.alignment = PP_ALIGN.CENTER
                    p.font.size = Pt(13); p.font.color.rgb = white if i == 0 else dark; p.font.bold = True
                    if i < 3:
                        ar = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(bx + w + 0.02),
                                                Inches(y0 + 0.2), Inches(0.18), Inches(0.32))
                        ar.fill.solid(); ar.fill.fore_color.rgb = accent
                        ar.line.fill.background(); ar.shadow.inherit = False
            elif kind == "quiz":     # 选项方块
                opts = [("A", "B"), ("C", "D")]
                x0, y0, w, hh = 4.0, 5.25, 1.2, 0.72
                for i, (a, b) in enumerate(opts):
                    bx = x0 + (i % 2) * (w + 0.25); by = y0 + (i // 2) * (hh + 0.14)
                    sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                            Inches(bx), Inches(by), Inches(w), Inches(hh))
                    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor.from_string("EAF0FF")
                    sh.line.color.rgb = accent; sh.line.width = Pt(1); sh.shadow.inherit = False
                    tf = sh.text_frame; p = tf.paragraphs[0]
                    p.text = a + " / " + b; p.alignment = PP_ALIGN.CENTER
                    p.font.size = Pt(13); p.font.color.rgb = dark; p.font.bold = True

        # 内容页
        total = len(slides) - 1
        for si, sd in enumerate(slides[1:], start=1):
            s = prs.slides.add_slide(blank)
            rect(s, 0, 0, 13.333, 7.5, bg)
            rect(s, 0, 0, 13.333, 1.0, accent)
            txt(s, 0.6, 0.16, 12.1, 0.7, sd["title"], 26, white, True)
            # 右上角大图标
            txt(s, 11.2, 1.2, 1.7, 1.7, sd.get("icon", "📖"), 64, accent, False, PP_ALIGN.RIGHT)
            # 正文（更大、换行）
            tb = txt(s, 1.0, 1.35, 11.2, 3.3, sd["body"], 20, dark, False)
            tf = tb.text_frame; tf.paragraphs[0].line_spacing = 1.25
            # 图解带（难度阶梯 + 主题示意图）
            kind = ("flow" if "讲解" in sd["title"] or "核心" in sd["title"] else
                    "cards" if "示例" in sd["title"] else
                    "quiz" if "小练" in sd["title"] else
                    "progress" if "小结" in sd["title"] else
                    "steps" if "要学" in sd["title"] else "flow")
            diagram(s, kind, content["难度"])
            # 要点
            y = 5.05
            for b in sd["bullet"]:
                if not b:
                    continue
                rect(s, 6.9, y + 0.15, 0.2, 0.2, accent)
                txt(s, 7.35, y, 5.6, 0.5, b, 15, dark, False)
                y += 0.52
            txt(s, 11.4, 6.85, 1.3, 0.4, f"{si}/{total}", 12, accent, True, PP_ALIGN.RIGHT)
        prs.save(str(path))
        kind = "pptx"
    except Exception:
        md_filename = f"教学PPT_{m['title']}_{prof['name']}.md"
        path = out_dir / md_filename
        lines = [f"# {m['title']}（{prof['name']}）", ""]
        for s in slides:
            lines += [f"## {s['title']}", s["body"], ""]
            lines += [f"- {b}" for b in s["bullet"]]
            lines += [""]
        path.write_text("\n".join(lines), encoding="utf-8")
        kind = "md"
        filename = md_filename
    return {"type": "ppt", "kind": kind, "path": str(path), "filename": filename,
            "title": m["title"], "stage_name": prof["name"], "slides": slides}


def generate_word(module_id: str, stage: str, out_dir=None,
                  textbook_id: str | None = None) -> dict:
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage, textbook_id)
    prof = stage_engine.stage_profile(stage)
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"讲义_{m['title']}_{prof['name']}.docx"
    path = out_dir / filename
    try:
        from docx import Document
        doc = Document()
        doc.add_heading(f"{m['title']}（{prof['name']}）", 0)
        doc.add_paragraph(f"模块简介：{m['summary']}")
        doc.add_heading("核心讲解", level=1)
        doc.add_paragraph(content["讲解"])
        doc.add_heading("示例", level=1)
        doc.add_paragraph(content["示例"])
        doc.add_heading("互动方式", level=1)
        for it in content["互动"]:
            doc.add_paragraph("• " + it, style="List Bullet")
        doc.add_heading("随堂小练", level=1)
        q = content["quiz"]
        doc.add_paragraph(q["question"])
        for i, opt in enumerate(q.get("options", [])):
            doc.add_paragraph(f"  {'ABCD'[i]}. {opt}")
        doc.save(str(path))
        kind = "docx"
    except Exception:
        md_filename = f"讲义_{m['title']}_{prof['name']}.md"
        path = out_dir / md_filename
        path.write_text(f"# {m['title']}\n\n{content['讲解']}\n\n示例：{content['示例']}",
                        encoding="utf-8")
        kind = "md"
        filename = md_filename
    return {"type": "word", "kind": kind, "path": str(path), "filename": filename,
            "title": m["title"], "stage_name": prof["name"]}


def generate_video_script(module_id: str, stage: str, out_dir=None) -> dict:
    """生成可交付给文生视频/图生视频模型的教学视频分镜脚本。"""
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage)
    prof = stage_engine.stage_profile(stage)
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = [
        {"shot": 1, "scene": f"标题页：{m['title']}", "action": "出现标题与卡通教师形象",
         "narration": f"今天我们来认识「{m['title']}」。"},
        {"shot": 2, "scene": "核心讲解", "action": f"动画演示：{content['讲解'][:40]}…",
         "narration": content["讲解"]},
        {"shot": 3, "scene": "生活示例", "action": "真人/卡通场景演绎",
         "narration": content["示例"]},
        {"shot": 4, "scene": "互动提问", "action": "弹出选择题",
         "narration": f"来试试：{content['quiz']['question']}"},
        {"shot": 5, "scene": "小结", "action": "知识点回顾卡片", "narration": "记住这些关键词："
         + "、".join(m["keywords"][:4]) + "，下节课见！"},
    ]
    data = {"title": m["title"], "stage_name": prof["name"], "shots": shots}
    path = out_dir / f"视频脚本_{m['title']}_{prof['name']}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"type": "video_script", "path": str(path), "filename": path.name,
            "title": m["title"], "stage_name": prof["name"], "shots": shots}