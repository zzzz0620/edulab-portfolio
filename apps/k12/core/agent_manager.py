"""
agent_manager.py —— “四老师”多智能体协作
四位各有分工的“AI老师”组成协作团队，由管理器做意图路由与协同调度：

  导学老师 guide      —— 引入新章节、讲解知识、主动发起学习引导
  伴学老师 companion  —— 随堂答疑、陪伴互动、鼓励
  诊断老师 diagnosis  —— 出题、游戏化练习、AI 批改、定位薄弱点
  实践老师 practice   —— 编程/动手实践任务引导

学习闭环：导学讲解 → 伴学陪伴答疑 → 诊断测一测 → 实践练一练 → 错题进错题本
→ 个性化闭环降难度再推荐。对应“智能体设计合理性 + 多模态交互 + 个性化”。
"""
from __future__ import annotations
import re
import time
from typing import Callable

import config
from pathlib import Path
from core import stage_engine
from core.knowledge import k12_ai_knowledge as kb
from core.multimodal import (dialogue_qa, material_gen, picture_book,
                             game_exercise, animation_explain, courseware,
                             video_generator)
from core.personalization import ProfileStore, get_store
from core.llm_backend import get_backend


# ---------------------------------------------------------------------------
# 四老师定义
# ---------------------------------------------------------------------------
TEACHERS = {
    "guide": {"id": "guide", "name": "导学老师", "icon": "🧭",
              "role": "带你入门、讲解新知识、制定学习路径"},
    "companion": {"id": "companion", "name": "伴学老师", "icon": "💬",
                  "role": "随时陪你答疑、聊AI、鼓励你"},
    "diagnosis": {"id": "diagnosis", "name": "诊断老师", "icon": "📝",
                  "role": "出题考考你、批改、找出薄弱点"},
    "practice": {"id": "practice", "name": "实践老师", "icon": "🛠️",
                 "role": "带你动手编程、做项目、把知识用起来"},
}


# ---------------------------------------------------------------------------
# 意图分类（规则优先，LLM 可选增强）
# ---------------------------------------------------------------------------
_GUIDE_KW = ["导学", "讲解", "介绍", "认识", "是什么", "开始学", "学什么", "新章节", "下一章", "本章", "第一节", "下一节"]
_COMPANION_KW = ["你好", "在吗", "陪", "聊聊", "为什么", "怎么办", "能不能", "举例", "再说", "我不懂", "帮帮我", "讲一下"]
_DIAGNOSIS_KW = ["练习", "测验", "出题", "考考", "题目", "批改", "闯关", "游戏", "测一测", "小测", "习题", "错题", "前测", "后测", "考试"]
_PRACTICE_KW = ["编程", "代码", "写程序", "实践", "动手", "项目", "python", "scratch", "运行", "调试"]
_REVIEW_KW = ["复习", "巩固", "重学", "再来一遍", "再讲一遍", "错题本"]


def classify_intent(text: str) -> str:
    t = text.lower()
    if any(k in t for k in _DIAGNOSIS_KW):
        return "diagnosis"
    if any(k in t for k in _PRACTICE_KW):
        return "practice"
    if any(k in t for k in _GUIDE_KW):
        return "guide"
    if any(k in t for k in _COMPANION_KW):
        return "companion"
    return "companion"


# ---------------------------------------------------------------------------
# 各老师的处理函数
# ---------------------------------------------------------------------------
def _guide(user_id, profile, message, module_id=None):
    """导学：讲解知识 + 推荐可生成的教学材料。"""
    llm = get_backend()
    if not module_id:
        # 从问题中检索章节；否则按所选教材的顺序给下一章
        m = dialogue_qa._pick_module(message, profile.stage)
        if m:
            module_id = m["module_id"]
        else:
            order = kb.textbook_stage_order(
                getattr(profile, "textbook", kb.DEFAULT_TEXTBOOK), profile.stage)
            module_id = next((mid for mid in order if mid not in profile.mastered),
                             order[0] if order else "what_is_ai")
    if not module_id:
        module_id = "what_is_ai"
    tb = getattr(profile, "textbook", kb.DEFAULT_TEXTBOOK)
    expl = stage_engine.explain(module_id, profile.stage, textbook_id=tb)
    _m = kb.get_module(module_id)
    _prof = stage_engine.stage_profile(profile.stage)
    _fname = {
        "ppt": f"教学PPT_{_m['title']}_{_prof['name']}.pptx",
        "word": f"讲义_{_m['title']}_{_prof['name']}.docx",
        "animation": f"动画_{_m['title']}_{_prof['name']}.html",
        "picture_book": f"绘本_{_m['title']}_{_prof['name']}.html",
        "courseware": f"课件_{_m['title']}_{_prof['name']}.html",
        "video": f"教学视频_{_m['title']}_{_prof['name']}.mp4",
    }
    _ALT_EXT = {
        "ppt": [".pptx", ".md"],
        "word": [".docx", ".md"],
        "animation": [".html"],
        "picture_book": [".html"],
        "courseware": [".html"],
        "video": [".mp4"],
    }
    def _gen(kind, fn):
        base = _fname[kind].rsplit(".", 1)[0]
        out_dir = Path(config.OUTPUT_DIR)
        for ext in _ALT_EXT.get(kind, [""]):
            exp = out_dir / (base + ext)
            if exp.exists() and exp.stat().st_size > 100:
                return {"path": str(exp), "filename": exp.name}
        try:
            result = fn()
        except Exception:
            return {}
        if isinstance(result, dict) and result.get("path"):
            return result
        return {}
    materials = {
        "ppt": _gen("ppt", lambda: material_gen.generate_ppt(module_id, profile.stage, textbook_id=tb)),
        "word": _gen("word", lambda: material_gen.generate_word(module_id, profile.stage, textbook_id=tb)),
        "animation": _gen("animation", lambda: animation_explain.generate_animation(module_id, profile.stage)),
        "picture_book": _gen("picture_book", lambda: picture_book.generate_picture_book(module_id, profile.stage, textbook_id=tb)),
        "courseware": _gen("courseware", lambda: courseware.generate_courseware(module_id, profile.stage)),
        "video": _gen("video", lambda: video_generator.generate_video(module_id, profile.stage, textbook_id=tb)),
    }
    # 高中学段不提供绘本（改为算法讲解、项目式学习；低龄才以绘本为主）
    if profile.stage == "L4":
        materials.pop("picture_book", None)
    profile.record_interaction(module_id, "guide_teach", expl["title"])
    _, src = dialogue_qa._rag_context(message, profile.stage, _m, tb, profile)
    return {
        "teacher": "guide", "module_id": module_id,
        "content": f"{expl['讲解']}\n\n举个例子：{expl['示例']}",
        "title": expl["title"], "icon": expl["icon"],
        "materials": {k: v for k, v in materials.items() if v.get("path")},
        "sources": list(dict.fromkeys(src)),
        "next": profile.next_guide(),
    }


def _companion(user_id, profile, message, module_id=None):
    """伴学：答疑 + 鼓励 + 主动陪伴。"""
    llm = get_backend()
    r = dialogue_qa.answer(message, profile.stage, llm=llm, module_id=module_id,
                           textbook_id=getattr(profile, "textbook", kb.DEFAULT_TEXTBOOK),
                           profile=profile)
    profile.record_interaction(r.get("module_id") or "", "dialogue", message[:40])
    return {"teacher": "companion", "module_id": r.get("module_id"),
            "content": r["answer"], "title": r.get("title"),
            "sources": r.get("sources", [])}


def _diagnosis(user_id, profile, message, module_id=None):
    """诊断：生成游戏化闯关 + 批改。"""
    if not module_id:
        m = dialogue_qa._pick_module(message, profile.stage)
        module_id = m["module_id"] if m else (profile.current_module or "how_machine_learns")
    profile.current_module = module_id
    game = game_exercise.make_level_game(module_id, profile.stage, levels=3, llm=get_backend(),
                                         textbook_id=getattr(profile, "textbook", kb.DEFAULT_TEXTBOOK))
    profile.record_interaction(module_id, "game_start")
    return {"teacher": "diagnosis", "module_id": module_id, "game": game,
            "content": f"来闯关吧！共3关，全部答对可得满星。主题：{game['title']}"}


def _practice(user_id, profile, message, module_id=None):
    """实践：给出编程/动手任务。读取转诊便签，针对性强化薄弱点（四老师协作链）。"""
    if not module_id:
        handoff = getattr(profile, "handoff", None)
        if handoff and handoff.get("weak_points"):
            module_id = handoff["weak_points"][0]
        else:
            module_id = "programming"
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, profile.stage,
                                   getattr(profile, "textbook", kb.DEFAULT_TEXTBOOK))
    prof = stage_engine.stage_profile(profile.stage)
    task = _practice_task(module_id, profile.stage)
    # —— 四老师共享记忆：读取诊断老师写下的转诊便签，针对性接诊薄弱点 ——
    handoff = getattr(profile, "handoff", None)
    handoff_note = ""
    if handoff and handoff.get("from") == "diagnosis":
        weak = handoff.get("weak_points", []) or []
        if weak:
            weak_titles = "、".join((kb.get_module(w) or {}).get("title", w) for w in weak[:3])
            handoff_note = (f"\n\n🤝 实践老师已接收「诊断老师」转诊：诊断发现你在【{weak_titles}】上还有薄弱点，"
                            f"我们针对它做一次动手强化，把知识用起来更牢。")
            task["hint"] = f"（接诊转诊：针对薄弱点【{weak_titles}】动手巩固）" + task["hint"]
        profile.clear_handoff()   # 接诊完成后清空便签，形成完整闭环
    profile.record_interaction(module_id, "practice", task.get("task", "")[:40])
    return {"teacher": "practice", "module_id": module_id,
            "title": m["title"],
            "content": f"一起来动手吧！任务：{task['task']}\n\n提示：{task['hint']}\n\n参考代码（{task.get('lang','Python')}）：\n```{task.get('lang','python')}\n{task['code']}\n```" + handoff_note,
            "task": task, "handoff_received": bool(handoff_note)}


def _practice_task(module_id: str, stage: str) -> dict:
    """按学段给出实践任务与预置代码框架。"""
    prof = stage_engine.stage_profile(stage)
    if stage in ("L1", "L2"):
        return {"task": "用Scratch拖积木让角色移动并说‘你好，AI’", "hint": "使用【移动10步】和【说】积木",
                "lang": "scratch", "code": "# 图形化编程（Scratch积木示例）\n# [当绿旗被点击]\n# [说 '你好，AI' 2秒]\n# [移动 10 步]"}
    if stage == "L3":
        return {"task": "写一个Python函数，输入一个列表，返回其中所有偶数", "hint": "用 def + 循环 + 取余判断",
                "lang": "python", "code": "def even_numbers(nums):\n    # TODO: 返回列表中的偶数\n    return [x for x in nums if x % 2 == 0]\n\nprint(even_numbers([1, 2, 3, 4, 5, 6]))  # 期望 [2, 4, 6]"}
    return {"task": "用FastAPI写一个能返回‘你好，AI通识课’的接口", "hint": "pip install fastapi uvicorn",
            "lang": "python", "code": "from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get('/')\ndef home():\n    return {'message': '你好，AI通识课'}\n\n# uvicorn main:app --reload"}


# ---------------------------------------------------------------------------
# 管理器
# ---------------------------------------------------------------------------
class AgentManager:
    def __init__(self, store: ProfileStore | None = None):
        self.store = store or get_store()

    def handle(self, user_id: str, message: str, stage: str | None = None,
               module_id: str | None = None) -> dict:
        profile = self.store.load(user_id)
        if stage:
            profile.stage = stage
        profile.user_id = user_id
        intent = classify_intent(message)
        handler = {"guide": _guide, "companion": _companion,
                   "diagnosis": _diagnosis, "practice": _practice}[intent]
        result = handler(user_id, profile, message, module_id)
        result["intent"] = intent
        result["teacher_info"] = TEACHERS[intent]
        self.store.save(profile)
        return result

    # 诊断批改入口（前端提交答案后调用）
    def grade(self, user_id: str, module_id: str, submissions: list[dict],
              game: dict | None = None) -> dict:
        profile = self.store.load(user_id)
        if game:
            grade = game_exercise.grade_game(game, submissions)
        else:
            grade = game_exercise.grade(module_id, profile.stage, submissions, llm=get_backend(),
                                        textbook_id=getattr(profile, "textbook", kb.DEFAULT_TEXTBOOK))
        profile.record_quiz(module_id, grade)
        # 诊断→实践/导学 转诊链：写"转诊便签"（四老师共享记忆，含薄弱点清单）
        weak_points = [w for w in profile.weak_modules()
                       if w in [d.get("module_id", module_id) for d in profile.wrong_book]]
        weak_points = list(dict.fromkeys(weak_points))[:3]
        score = grade.get("score", 0)
        if score < 60:
            profile.set_handoff({"from": "diagnosis", "to": "practice",
                                 "weak_points": weak_points or [module_id],
                                 "reason": "这块还不够熟，建议动手做一遍巩固。", "ts": time.time()})
            grade["referral"] = {
                "from": "diagnosis", "to": "practice", "reason": "这块还不够熟，建议动手做一遍巩固。",
                "weak_points": weak_points or [module_id],
                "tip": "去「编程实践」用代码把「" + module_id + "」这个知识用起来，比只看更牢。",
            }
        elif score >= 80:
            nxt = profile.next_guide()
            nxt_mid = nxt["module_id"] if nxt else None
            profile.set_handoff({"from": "diagnosis", "to": "guide",
                                 "weak_points": [], "next_module": nxt_mid,
                                 "reason": "掌握得很好，建议推进下一章。", "ts": time.time()})
            grade["referral"] = {
                "from": "diagnosis", "to": "guide", "reason": "掌握得很好！",
                "weak_points": [], "tip": "可以进入下一章，让导学老师带你去新知识。",
            }
        else:
            grade["referral"] = {
                "from": "diagnosis", "to": "diagnosis", "reason": "做几道复习题巩固。",
                "weak_points": weak_points or [module_id],
                "tip": "再闯一关同类题，巩固刚刚的知识点。",
            }
        self.store.save(profile)
        grade["teacher"] = "diagnosis"
        grade["recommendations"] = profile.get_recommendations(2)
        grade["difficulty_trail_count"] = len(profile.difficulty_trail)
        return grade

    # 主动发起引导
    def proactive_guide(self, user_id: str) -> dict | None:
        profile = self.store.load(user_id)
        nxt = profile.next_guide()
        if not nxt:
            return None
        return {"teacher": "guide", "module_id": nxt["module_id"],
                "title": nxt["title"], "icon": nxt["icon"],
                "content": f"嗨，我是导学老师！要不要开始学习下一章「{nxt['title']}」？"
                           f"我会先给你讲解，再让伴学陪你、诊断考考你、实践带你动手。"}


# 全局单例
_manager: AgentManager | None = None


def get_manager() -> AgentManager:
    global _manager
    if _manager is None:
        _manager = AgentManager()
    return _manager