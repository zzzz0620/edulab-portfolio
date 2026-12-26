"""
courseware.py —— ① 多模态教学（HTML 互动课件，方案A 视觉担当）
把一节课做成“可翻页、可朗读、带随堂题、可跳转讲解动画”的精美 HTML 课件，
配色/内容/难度随学段不同：低年级口语化+自动朗读，高中偏原理+无朗读。

内容来源：优先用大模型按学段写完整讲稿（现场生成），失败退回知识库分学段内容。
"""
from __future__ import annotations
from html import escape
from pathlib import Path

import config
from core.knowledge import k12_ai_knowledge as kb
from core import stage_engine
from core.llm_backend import get_backend

_THEME = {
    "L1": ("FF8C42", "FFF1E6", True),
    "L2": ("2AA0E0", "E3F4FF", True),
    "L3": ("43A047", "E8F5E9", False),
    "L4": ("5E35B1", "EDE7F6", False),
}
_ICONS = ["📘", "🎯", "📖", "🌟", "✏️", "🎉"]


def _llm_narration(m: dict, content: dict, stage: str) -> dict | None:
    """让大模型按学段为每个知识点写一段年龄合适的讲解；失败返回 None。"""
    llm = get_backend()
    if not (llm and llm.available()):
        return None
    stage_name = stage_engine.stage_profile(stage)["name"]
    points = m.get("points", [])
    sys_p = (
        "你是K12人工智能通识课的课件作者。请为「" + m['title'] + "」给" + stage_name +
        "的学生写课件讲解稿。语言必须贴合年龄段（低年级口语化短句、有画面感；"
        "高中侧重概念与原理，表达准确）。为下面每个知识点各写一段60-100字的讲解。"
        "只输出JSON：{\"notes\":{\"知识点1\":\"讲解…\",\"知识点2\":\"讲解…\"}}，"
        "不要任何其他文字。")
    user_p = ("知识点列表：" + "、".join(points) + "。参考讲解：" + (content['讲解'] if content else ""))
    try:
        j = llm.chat_json([{"role": "system", "content": sys_p},
                           {"role": "user", "content": user_p}], temperature=0.6)
        notes = j.get("notes") or {}
        if notes and any(notes.values()):
            return notes
        return None
    except Exception:
        return None


def generate_courseware(module_id: str, stage: str, out_dir=None) -> dict:
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage)
    prof = stage_engine.stage_profile(stage)
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"课件_{m['title']}_{prof['name']}.html"
    path = out_dir / filename

    accent_hex, bg_hex, low_age = _THEME.get(stage, _THEME["L2"])
    accent, bg = "#" + accent_hex, "#" + bg_hex
    title = m["title"]
    icon = m.get("icon", "📖")
    summary = m["summary"]
    points = m.get("points", [])
    intro = content["讲解"] if content else summary
    example = content["示例"] if content else ""
    quiz = content["quiz"] if content else {}
    notes = _llm_narration(m, content, stage)

    # 构造页面列表
    slides = []
    slides.append({"title": "封面", "kind": "cover", "body": summary,
                   "sub": prof["name"] + " · AI 通识课堂", "icon": icon})
    slides.append({"title": "这节课要学什么", "kind": "agenda", "body": "",
                   "icon": "🎯", "points": points or []})
    # 知识点页
    for i, pt in enumerate(points or []):
        body = (notes or {}).get(pt) or (intro if i == 0 else f"本节跟着导学老师一起把《{pt}》学明白。")
        slides.append({"title": pt, "kind": "point", "body": body, "icon": _ICONS[i % len(_ICONS)]})
    slides.append({"title": "核心讲解", "kind": "body", "body": intro, "icon": "📖"})
    slides.append({"title": "生活示例", "kind": "body", "body": example or "结合身边的生活想一想。",
                   "icon": "🌟", "ask": "动动脑：你能再举一个身边的例子吗？"})
    slides.append({"title": "随堂小练", "kind": "quiz", "body": quiz.get("question", ""),
                   "icon": "✏️", "options": quiz.get("options", []), "answer": quiz.get("answer"),
                   "hint": quiz.get("hint", "")})
    slides.append({"title": "本节小结", "kind": "end", "body": f"你已经学完了「{title}」！",
                   "icon": "🎉", "kw": "、".join(m["keywords"][:4])})

    n = len(slides)
    cards = []
    for i, s in enumerate(slides):
        body = escape(s["body"]) if s.get("body") else ""
        sub = f'<div class="sub">{escape(s["sub"])}</div>' if s.get("sub") else ""
        if s["kind"] == "cover":
            inner = f'<div class="cover-ic">{s["icon"]}</div><div class="cover-t">{escape(title)}</div>{sub}<div class="cover-s">{escape(body)}</div>'
        elif s["kind"] == "agenda":
            pts = "".join(f'<div class="ag-item">▸ {escape(p)}</div>' for p in s["points"])
            inner = f'<div class="ico-big">🎯</div><div class="ct">{escape(s["title"])}</div><div class="ag">{pts}</div>'
        elif s["kind"] == "point":
            inner = f'<div class="ico-big">{s["icon"]}</div><div class="ct">{escape(s["title"])}</div><div class="bd">{body}</div>'
        elif s["kind"] == "quiz":
            opts = "".join(
                f'<label class="opt" onclick="pick({i},{oi},this)">{chr(65 + oi)}. {escape(o)}</label>'
                for oi, o in enumerate(s["options"]))
            inner = (f'<div class="ico-big">✏️</div><div class="ct">随堂小练</div>'
                     f'<div class="bd q">{escape(s["body"])}</div>{opts}'
                     f'<button class="btn" onclick="check({i},this)">看看答对了吗</button>'
                     f'<div class="fb"></div>')
        elif s["kind"] == "end":
            inner = f'<div class="ico-big">🎉</div><div class="ct">{escape(s["body"])}</div><div class="bd">记住关键词：{escape(s["kw"])}</div>'
        else:
            ask = f'<div class="ask">{escape(s["ask"])}</div>' if s.get("ask") else ""
            inner = f'<div class="ico-big">{s["icon"]}</div><div class="ct">{escape(s["title"])}</div><div class="bd">{body}</div>{ask}'
        cards.append(f'<section class="slide{ " cover" if s["kind"] == "cover" else ""}">{inner}</section>')

    dots = "".join(f'<span class="dot" onclick="go({i})"></span>' for i in range(n))
    auto_speak = "true" if low_age else "false"
    html = f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>课件 · {escape(title)}</title>
<style>
body{{margin:0;font-family:'PingFang SC','Microsoft YaHei',sans-serif;background:{bg};color:#333;display:flex;align-items:center;justify-content:center;min-height:100vh}}
.deck{{width:min(980px,94vw);background:#fff;border-radius:22px;box-shadow:0 12px 40px rgba(0,0,0,.12);overflow:hidden;position:relative}}
.top{{background:{accent};color:#fff;padding:14px 26px;display:flex;align-items:center;justify-content:space-between;font-size:15px;font-weight:600}}
.top .prog{{opacity:.9}}
.stage{{position:relative;min-height:440px}}
.slide{{display:none;padding:34px 44px;animation:in .45s;text-align:left}}
.slide.on{{display:block}}
.ico-big{{font-size:64px;text-align:center;margin-bottom:6px}}
.ct{{font-size:26px;font-weight:700;color:{accent};margin:6px 0 14px}}
.bd{{font-size:19px;line-height:1.85;color:#1f2937}}
.sub{{font-size:15px;color:#ffffff;opacity:.95;margin:6px 0}}
.cover-ic{{font-size:90px;text-align:center;margin:20px 0}}
.cover-t{{font-size:40px;font-weight:800;text-align:center;color:#fff}}
.cover-s{{font-size:18px;text-align:center;margin-top:14px;color:#fff;line-height:1.7}}
.slide.cover{{background:{accent};color:#fff}}
.ag-item{{font-size:18px;margin:8px 0;padding:10px 14px;background:#f5f7fb;border-radius:10px}}
.ask{{margin-top:14px;color:{accent};font-weight:600}}
.opt{{display:block;margin:8px 0;padding:11px 15px;border:2px solid #e5e9f0;border-radius:12px;cursor:pointer;font-size:17px}}
.opt.sel{{border-color:{accent};background:{bg}}}
.btn{{background:{accent};color:#fff;border:0;padding:10px 22px;border-radius:12px;font-size:16px;cursor:pointer;margin-top:12px}}
.fb{{margin-top:10px;font-size:18px;font-weight:600;min-height:26px}}
.nav{{display:flex;align-items:center;justify-content:space-between;padding:14px 26px;background:#fafafa;border-top:1px solid #eee}}
.nav button{{padding:9px 20px;border:0;border-radius:10px;background:{accent};color:#fff;font-size:15px;cursor:pointer}}
.nav button:disabled{{background:#ddd}}
.dots{{display:flex;gap:7px}}
.dot{{width:10px;height:10px;border-radius:50%;background:#d5dbe4;cursor:pointer}}
.dot.on{{background:{accent}}}
@keyframes in{{from{{opacity:0;transform:translateY(10px)}}to{{opacity:1;transform:none}}}}
</style></head><body>
<div class="deck"><div class="top"><span>📚 {escape(title)} · 课件</span><span class="prog" id="prog">1/{n}</span></div>
<div class="stage">{''.join(cards)}</div>
<div class="nav">
<button id="prev" onclick="mv(-1)">← 上一页</button>
<div class="dots">{dots}</div>
<button id="readBtn" onclick="rd()">🔊 读这一页</button>
<button id="next" onclick="mv(1)">下一页 →</button>
</div></div>
<script>
let cur=0, sl=document.querySelectorAll('.slide'), dots=document.querySelectorAll('.dot');
let voiceOn={auto_speak};
function show(i){{sl.forEach((s,k)=>s.classList.toggle('on',k===i));dots.forEach((d,k)=>d.classList.toggle('on',k===i));
 document.getElementById('prog').textContent=(i+1)+'/'+sl.length;
 document.getElementById('prev').disabled=i===0;document.getElementById('next').disabled=i===sl.length-1;
 if(voiceOn)setTimeout(rd,180);}}
function mv(d){{cur=Math.max(0,Math.min(sl.length-1,cur+d));show(cur);}}
function go(i){{cur=i;show(cur);}}
function rd(){{let t=sl[cur].textContent;if(!('speechSynthesis' in window))return;
 window.speechSynthesis.cancel();let u=new SpeechSynthesisUtterance(t.replace('读这一页','').trim());u.lang='zh-CN';u.rate=0.92;
 let vs=window.speechSynthesis.getVoices().filter(v=>v.lang&&v.lang.toLowerCase().startsWith('zh'));if(vs.length)u.voice=vs[0];window.speechSynthesis.speak(u);}}
function pick(si,oi,el){{el.closest('.slide').querySelectorAll('.opt').forEach(o=>o.classList.remove('sel'));el.classList.add('sel');sl[si].dataset.pick=oi;}}
function check(si,btn){{let slide=sl[si], val=slide.dataset.pick, fb=slide.querySelector('.fb');
 if(val===undefined){{fb.textContent='请先选一个答案哦';fb.style.color='#f59e0b';return;}}
 let ok=parseInt(val)===parseInt('{escape(str(quiz.get("answer"))) if quiz.get("answer") is not None else ""}');
 fb.textContent=ok?'🎉 答对啦，你真棒！':'🤔 再想想，提示：{escape(quiz.get("hint",""))}';
 fb.style.color=ok?'#16a34a':'#dc2626';}}
document.getElementById('readBtn').addEventListener('click',rd);
show(0);
</script></body></html>"""
    path.write_text(html, encoding="utf-8")
    return {"type": "courseware", "path": str(path), "filename": filename,
            "title": m["title"], "stage_name": prof["name"], "slides": n}


def generate_all_for_stage(stage: str, out_dir=None) -> list[str]:
    """预生成某学段全部章节的课件（提前备好，演示即开即用）。"""
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for m in kb.list_modules(stage):
        res = generate_courseware(m["module_id"], stage, out_dir)
        made.append(res["filename"])
    return made
