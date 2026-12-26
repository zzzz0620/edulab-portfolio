"""
picture_book.py —— ③ 绘本生成（面向低龄学段，也可用于其他学段）
将知识点编排为“图文并茂、可翻页、带互动提问”的 HTML 绘本。

离线模式：用带插画风格的内置 SVG/emoji 构图，保证开箱即演示；
在线模式：可在产物中预留“文生图提示词（image_prompt）”，接入真实
文生图模型（如 seedream）后把图片 URL 注入绘本页面。
"""
from __future__ import annotations
import json
from html import escape
from pathlib import Path

import config
from core.knowledge import k12_ai_knowledge as kb
from core import stage_engine
from core.llm_backend import get_backend


# 用 emoji 作为离线插画的简单主题色映射，兼顾演示美观
_THEME = {
    "L1": ("#FFE7BA", "#FF8C42"),
    "L2": ("#D6F5FF", "#2AA0E0"),
    "L3": ("#E8F5E9", "#43A047"),
    "L4": ("#EDE7F6", "#5E35B1"),
}


def _pages(module_id: str, stage: str, page_count: int = 4,
           textbook_id: str | None = None) -> list[dict]:
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage, textbook_id)
    icon = m.get("icon", "🤖")
    intro = content["讲解"]
    example = content["示例"]
    quiz = content["quiz"]
    low = stage in ("L1", "L2")
    hook = (f"小朋友，今天我们一起读一个关于{m['title']}的小故事吧！" if low
            else f"今天我们来认识「{m['title']}」。")
    pages = [
        {"title": ("神奇的朋友「" + m['title'] + "」") if low else f"认识「{m['title']}」",
         "narration": hook + intro,
         "illustration": icon, "image_prompt": f"卡通绘本插图，主题：{m['title']}，低龄友好风格，大色块，可爱",
         "question": None, "answer": None},
        {"title": "生活中的它",
         "narration": ("看！" + example + ("你还能在生活里找到它吗？" if low else "")) if low else f"看！{example}",
         "illustration": "🌟", "image_prompt": f"绘本插图：{example[:30]}", "question": None, "answer": None},
        {"title": "想一想",
         "narration": ("读完这个小故事，来回答一个小问题吧！你真棒！" if low
                       else "读完上面的内容，试着回答下面的小问题吧！"),
         "illustration": "💡", "image_prompt": "思考的卡通灯泡与小朋友",
         "question": quiz["question"], "options": quiz.get("options", []),
         "answer": quiz.get("answer")},
    ]
    if len(pages) < page_count:
        kw = "、".join(m["keywords"][:4])
        pages.append({"title": "你会啦！",
                      "narration": (f"你真棒，学会了{m['title']}！记住：{kw}，我们下个故事见！" if low
                                    else f"恭喜你学完了「{m['title']}」，记住关键词：{kw}。我们下个故事见！"),
                      "illustration": "🎉", "image_prompt": "庆祝成功的小朋友插画",
                      "question": None, "answer": None})
    return pages
def _focused_pages(m: dict, content: dict, point: str) -> list[dict]:
    """针对单个知识点生成聚焦绘本页面。"""
    icon = m.get("icon", "🤖")
    return [
        {"title": f"认识「{point}」",
         "narration": f"今天我们一起来读《{point}》。{content['讲解']}",
         "illustration": icon,
         "image_prompt": f"卡通绘本插图，主题：{point}，低龄友好大色块", "question": None, "answer": None},
        {"title": "生活中的它", "narration": f"看！{content['示例']}",
         "illustration": "🌟", "image_prompt": f"绘本插图：{content['示例'][:30]}",
         "question": None, "answer": None},
        {"title": "想一想", "narration": "读完上面的内容，试着回答下面的小问题吧！",
         "illustration": "💡", "image_prompt": "思考的卡通灯泡与小朋友",
         "question": content["quiz"]["question"],
         "options": content["quiz"].get("options", []),
         "answer": content["quiz"].get("answer")},
        {"title": "你会啦！", "narration": f"恭喜你读完了《{point}》！记住这个知识点：{point}。我们下个故事见！",
         "illustration": "🎉", "image_prompt": "庆祝成功的小朋友插画", "question": None, "answer": None},
    ]


def _llm_pages(m: dict, content: dict, stage: str, point: str | None) -> list[dict] | None:
    """用大模型现写一套新鲜、有创意、贴合年龄的 4 页绘本旁白；失败返回 None。"""
    llm = get_backend()
    if not (llm and llm.available()):
        return None
    stage_name = stage_engine.stage_profile(stage)["name"]
    topic = f"{m['title']}｜知识点：{point}" if point else m['title']
    sys_p = (
        "你是K12人工智能通识课的绘本作者。请为一个" + stage_name + "的孩子，把「" + topic + "」写成一本"
        "生动有趣、有创意、有画面感的4页小绘本旁白。要求：①语言贴合该年龄段"
        "（低年级口语化、短句、俏皮；高年级稍丰富）；②每个例子都要新鲜有创意，"
        "不要一直重复‘小爱同学/智能音箱/扫地机器人’这类老例子，多编新场景；"
        "③像讲故事一样有开头、有细节。只输出JSON："
        '{"pages":[{"title":"…","narration":"…"},{"title":"…","narration":"…"},'
        '{"title":"…","narration":"…"},{"title":"…","narration":"…"}]}，不要任何其他文字。')
    user_p = "主题讲解：" + (content['讲解'] if content else m.get('summary', ''))
    try:
        j = llm.chat_json([{"role": "system", "content": sys_p},
                           {"role": "user", "content": user_p}], temperature=0.85)
        ps = j.get("pages") or []
        if len(ps) < 3:
            return None
        quiz = content["quiz"] if content else {}
        out = []
        emoji = ["🤖", "🌟", "🎉"]
        for i, pg in enumerate(ps[:4]):
            title = pg.get("title") or (f"第{i + 1}页" if i < 3 else "你会啦")
            narration = pg.get("narration") or ""
            if i == 2:
                out.append({"title": "想一想", "narration": narration or "来回答一个小问题吧！",
                            "illustration": "💡", "image_prompt": "思考的卡通灯泡与小朋友",
                            "question": quiz.get("question"), "options": quiz.get("options", []),
                            "answer": quiz.get("answer")})
            else:
                out.append({"title": title, "narration": narration,
                            "illustration": emoji[i] if i < 3 else "🎉",
                            "image_prompt": f"绘本插图：{narration[:30]}", "question": None, "answer": None})
        return out
    except Exception:
        return None


def generate_picture_book(module_id: str, stage: str, out_dir=None,
                          image_urls: list[str] | None = None,
                          focus_point: str | None = None,
                          textbook_id: str | None = None) -> dict:
    m = kb.get_module(module_id)
    prof = stage_engine.stage_profile(stage)
    content = kb.get_stage_content(module_id, stage, textbook_id)
    pages = _llm_pages(m, content, stage, focus_point)
    if pages is None:
        if focus_point:
            pages = _focused_pages(m, content, focus_point)
        else:
            pages = _pages(module_id, stage, textbook_id=textbook_id)
    bg, accent = _THEME.get(stage, _THEME["L2"])
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    if focus_point:
        filename = f"绘本_{m['title']}_{prof['name']}_{focus_point}.html"
    else:
        filename = f"绘本_{m['title']}_{prof['name']}.html"
    path = out_dir / filename

    page_html = []
    for i, p in enumerate(pages):
        img = ""
        if image_urls and i < len(image_urls):
            img = f'<img src="{escape(image_urls[i])}" alt="" style="width:100%;border-radius:16px;">'
        elif p["illustration"]:
            img = f'<div style="font-size:96px;text-align:center;line-height:1.6;">{p["illustration"]}</div>'
        q_block = ""
        if p.get("question"):
            opts = "".join(
                f'<label class="opt"><input type="radio" name="q{i}" value="{oi}">'
                f'{escape(o)}</label>' for oi, o in enumerate(p.get("options", [])))
            q_block = (f'<div class="quiz" data-answer="{p["answer"]}" data-page="{i}">'
                       f'<div class="q">{escape(p["question"])}</div>{opts}'
                       f'<button onclick="check(this)" class="btn">看看答对了吗</button>'
                       f'<div class="fb"></div></div>')
        page_html.append(
            f'<section class="page"><h2>{escape(p["title"])}</h2>{img}'
            f'<p class="nar">{escape(p["narration"])}</p>{q_block}</section>')

    auto_speak = "true" if stage in ("L1", "L2") else "false"
    html = f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>绘本 · {escape(m['title'])}</title>
<style>
 body{{margin:0;font-family:'PingFang SC','Microsoft YaHei',sans-serif;background:{bg};color:#333;}}
 .book{{max-width:760px;margin:20px auto;background:#fff;border-radius:24px;box-shadow:0 8px 30px rgba(0,0,0,.12);overflow:hidden}}
 header{{background:{accent};color:#fff;padding:22px;text-align:center;font-size:22px}}
 .pages{{position:relative;min-height:480px}}
 .page{{display:none;padding:28px 34px;animation:fade .4s}}
 .page.active{{display:block}}
 .nar{{font-size:20px;line-height:1.8;margin:18px 0}}
 .opt{{display:block;margin:8px 0;padding:10px 14px;border:2px solid #eee;border-radius:12px;cursor:pointer;font-size:17px}}
 .opt:hover{{background:#f7f7f7}}
 .btn{{background:{accent};color:#fff;border:0;padding:10px 20px;border-radius:12px;font-size:16px;cursor:pointer;margin-top:10px}}
 .fb{{margin-top:10px;font-size:18px;min-height:24px}}
 nav{{display:flex;justify-content:space-between;padding:16px 34px;background:#fafafa;border-top:1px solid #eee}}
 nav button{{padding:10px 22px;border:0;border-radius:12px;background:{accent};color:#fff;font-size:16px;cursor:pointer}}
 nav button:disabled{{background:#ddd}}
 @keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}
</style></head><body>
<div class="book"><header>📖 {escape(m['title'])} · 绘本课堂{(' · ' + escape(focus_point)) if focus_point else ''}</header>
<div class="pages">{''.join(page_html)}</div>
<nav><button id="prev" onclick="move(-1)">← 上一页</button><button id="readBtn" onclick="readPage()">🔊 读这一页</button><button id="next" onclick="move(1)">下一页 →</button></nav>
</div>
<script>
 let cur=0, pages=document.querySelectorAll('.page');
 let voiceOn={auto_speak};
 function readPage(){{let n=document.querySelector('.page.active .nar');if(!n||!('speechSynthesis' in window))return;
  window.speechSynthesis.cancel();let u=new SpeechSynthesisUtterance(n.textContent);u.lang='zh-CN';u.rate=0.92;
  let vs=window.speechSynthesis.getVoices().filter(v=>v.lang&&v.lang.toLowerCase().startsWith('zh'));if(vs.length)u.voice=vs[0];window.speechSynthesis.speak(u);}}
 function show(i){{pages.forEach((p,k)=>p.classList.toggle('active',k===i));
  document.getElementById('prev').disabled=i===0;document.getElementById('next').disabled=i===pages.length-1;
  if(voiceOn)setTimeout(readPage,120);}}
 function move(d){{cur=Math.max(0,Math.min(pages.length-1,cur+d));show(cur);}}
 function check(btn){{let q=btn.parentElement, val=q.querySelector('input:checked');
  if(!val){{q.querySelector('.fb').innerHTML='请先选择一个答案哦';return;}}
  let ok=parseInt(val.value)===parseInt(q.dataset.answer);
  q.querySelector('.fb').innerHTML=ok?'🎉 答对啦！你真棒！':'🤔 再想想：'+q.querySelector('.q').textContent.slice(0,20)+'…';
 }}
 document.getElementById('readBtn').addEventListener('click',readPage);
 show(0);
</script></body></html>"""
    path.write_text(html, encoding="utf-8")
    return {"type": "picture_book", "path": str(path), "filename": filename,
            "title": m["title"], "stage_name": prof["name"], "pages": pages,
            "image_prompts": [p["image_prompt"] for p in pages if p.get("image_prompt")]}
