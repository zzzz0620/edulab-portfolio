"""
web/app.py —— FastAPI 后端（系统原型）
提供 REST 接口：对话/四老师调度、诊断批改、个性化推荐、学段与模块信息，
并把生成产物（PPT/Word/绘本/动画）暴露为可下载的静态资源。
"""
from __future__ import annotations
import os, sys, subprocess, tempfile
import uuid

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Annotated, Literal

UserId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{0,64}$")]
ExistingUserId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
StageId = Literal["L1", "L2", "L3", "L4"]

import config
from core import agent_manager, stage_engine
from core.knowledge import k12_ai_knowledge as kb
from core.llm_backend import get_backend
from core.personalization import get_store

app = FastAPI(title=config.APP_NAME, version=config.APP_VERSION)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in os.getenv("AI_TUTOR_CORS", "").split(",") if o.strip()], allow_methods=["*"],
                   allow_headers=["*"])

_manager = agent_manager.get_manager()
_store = get_store()
_backend = get_backend()

# 把生成产物目录作为静态可下载资源
app.mount("/outputs", StaticFiles(directory=str(config.OUTPUT_DIR)), name="outputs")


# ---------------- 运行时量化统计（P2：/api/stats 客观数据） ----------------
import time as _time
_RUNTIME = {"calls": {}, "ms": {}, "quiz": {"correct": 0, "total": 0},
            "gen": {"ok": 0, "fail": 0}}


def _tick(name: str, t0: float, ok: bool = True):
    """记录一次端点的调用次数、累计耗时与成败（用于 /api/stats 客观证据）。"""
    _RUNTIME["calls"][name] = _RUNTIME["calls"].get(name, 0) + 1
    _RUNTIME["ms"][name] = _RUNTIME["ms"].get(name, 0) + (_time.time() - t0) * 1000
    if name in ("book", "explain_image"):
        key = "ok" if ok else "fail"
        _RUNTIME["gen"][key] = _RUNTIME["gen"].get(key, 0) + 1


@app.get("/api/stats")
def stats():
    """客观量化证据：生成成功率、平均响应、题目通过率、资产规模。"""
    n_assets = 0
    videos = 0
    try:
        for f in config.OUTPUT_DIR.iterdir():
            if f.is_file():
                n_assets += 1
                if f.name.startswith("教学视频_"):
                    videos += 1
    except Exception:
        pass
    q = _RUNTIME["quiz"]
    quiz_rate = round(q["correct"] / q["total"] * 100, 1) if q["total"] else None
    calls = dict(_RUNTIME["calls"])
    ms = {k: round(v / calls[k], 1) for k, v in _RUNTIME["ms"].items() if calls.get(k)}
    gen = dict(_RUNTIME["gen"])
    return {
        "assets": {"modules": kb.MODULE_COUNT, "textbooks": len(kb.TEXTBOOKS),
                   "standards_mapped": len(kb._STANDARD_MAP),
                   "generated_assets": n_assets, "teaching_videos": videos},
        "quiz_pass_rate": quiz_rate,
        "generation_success": round(gen["ok"] / (gen["ok"] + gen["fail"]) * 100, 1) if gen["ok"] + gen["fail"] else None,
        "avg_response_ms": ms, "calls": calls,
    }


# ---------------- 请求模型 ----------------
class ChatIn(BaseModel):
    user_id: UserId = ""
    message: str = Field(min_length=1, max_length=4000)
    stage: StageId | None = None
    module_id: str | None = None


class GradeIn(BaseModel):
    user_id: UserId = ""
    module_id: str
    submissions: list[dict]
    game: dict | None = None


class StageIn(BaseModel):
    user_id: UserId = ""
    stage: StageId


class TextbookIn(BaseModel):
    user_id: UserId = ""
    textbook_id: str


class InterestsIn(BaseModel):
    user_id: UserId = ""
    interests: list[str] = []


class BookIn(BaseModel):
    user_id: UserId = ""
    module_id: str
    stage: StageId
    point: str | None = None
    textbook_id: str | None = None


class RunIn(BaseModel):
    code: str
    lang: str = "python"
    module_id: str = ""


class AssessmentIn(BaseModel):
    user_id: UserId = ""
    module_id: str
    stage: StageId
    phase: Literal["pre", "post"]
    answer: int | None = None
    textbook_id: str | None = None


# 学段 → 交互侧重 / 难度标签（供“自动匹配学习计划”接口）
_FOCUS = {
    "L1": {"tags": ["语音对话", "绘本故事", "简单游戏"], "desc": "以语音对话、绘本故事、简单游戏为主",
           "act": "推荐先玩一局简单游戏，再一起读绘本巩固", "act_tab": "play"},
    "L2": {"tags": ["语音对话", "游戏化练习", "识图讲解"], "desc": "以语音对话、游戏化练习为主",
           "act": "推荐先玩一局游戏练习巩固", "act_tab": "play"},
    "L3": {"tags": ["对话问答", "编程实践", "动画讲解"], "desc": "以对话问答、编程实践、动画讲解为主",
           "act": "推荐进入编程实践动手验证", "act_tab": "code"},
    "L4": {"tags": ["编程实践", "算法讲解", "项目式学习"], "desc": "以编程实践、算法讲解、项目式学习为主",
           "act": "推荐进入编程实践完成项目式学习任务", "act_tab": "code"},
}
_DIFF_LABEL = {"L1": ("1~2", "入门"), "L2": ("2~3", "基础"), "L3": ("3~4", "进阶"), "L4": ("4~5", "挑战")}


# ---------------- 接口 ----------------
@app.get("/", response_class=HTMLResponse)
def index():
    idx = config.STATIC_DIR / "index.html"
    return FileResponse(str(idx)) if idx.exists() else HTMLResponse("<h1>前端缺失</h1>")


@app.get("/api/info")
def info():
    return {
        "app": config.APP_NAME, "version": config.APP_VERSION,
        "llm_mode": _backend.mode_name(), "llm_available": _backend.available(),
        "providers": _backend.available_providers(),
        "modules": kb.MODULE_COUNT, "stages": list(config.STAGES.keys()),
    }


@app.get("/api/stages")
def stages():
    return {"stages": config.STAGES}


@app.get("/api/modules")
def modules(stage: StageId | None = None):
    return {"modules": [{"module_id": m["module_id"], "title": m["title"],
                         "icon": m.get("icon", ""), "summary": m["summary"],
                         "points": m.get("points", [])}
                        for m in kb.list_modules(stage)]}


@app.get("/api/standards")
def standards():
    """课标对标清单：知识库科学性依据（义务信息科技课标 / 高中信息技术课标）。"""
    return {"curriculum": kb.CURRICULUM_STANDARDS, "standards": kb.standard_list()}


@app.get("/api/textbooks")
def textbooks():
    """可选教材清单（赛题"学生可选择…或教材"），前端提供教材选择入口。"""
    return {"textbooks": kb.textbook_list()}


@app.post("/api/select_textbook")
def select_textbook(body: TextbookIn):
    uid = body.user_id or uuid.uuid4().hex[:8]
    p = _store.load(uid)
    if body.textbook_id in kb.TEXTBOOKS:
        p.textbook = body.textbook_id
        _store.save(p)
    return {"user_id": uid, "textbook_id": p.textbook,
            "textbook_name": kb.TEXTBOOKS.get(p.textbook, {}).get("name", ""),
            "stage_order": kb.textbook_stage_order(p.textbook, p.stage),
            "profile": _profile_summary(p)}


@app.post("/api/set_interests")
def set_interests(body: InterestsIn):
    """显式兴趣偏好建模：学生选择感兴趣的章节，融入个性化推荐。"""
    uid = body.user_id or uuid.uuid4().hex[:8]
    p = _store.load(uid)
    p.set_interests(body.interests or [])
    _store.save(p)
    return {"user_id": uid, "interests": p.interests,
            "recommendations": p.get_recommendations(3)}


@app.get("/api/difficulty_trail")
def difficulty_trail(user_id: ExistingUserId):
    """难度梯度证据链：回放每次练习的难度、正确率、星级，可视化展示自适应降难度。"""
    uid = user_id or "default"
    p = _store.load(uid)
    return {"user_id": uid, "trail": p.difficulty_trail,
            "difficulty_map": p.difficulty_map,
            "handoff": p.handoff}


@app.post("/api/chat")
def chat(body: ChatIn):
    if body.module_id and not kb.get_module(body.module_id):
        raise HTTPException(status_code=404, detail="学习模块不存在")
    t0 = _time.time()
    uid = body.user_id or uuid.uuid4().hex[:8]
    r = _manager.handle(uid, body.message, body.stage, body.module_id)
    _tick("chat", t0)
    return r


@app.post("/api/grade")
def grade(body: GradeIn):
    if not kb.get_module(body.module_id):
        raise HTTPException(status_code=404, detail="学习模块不存在")
    t0 = _time.time()
    uid = body.user_id or uuid.uuid4().hex[:8]
    r = _manager.grade(uid, body.module_id, body.submissions, game=body.game)
    # 累计题目通过率
    _RUNTIME["quiz"]["correct"] += r.get("correct", 0)
    _RUNTIME["quiz"]["total"] += r.get("total", 0)
    _tick("grade", t0)
    return r


@app.post("/api/select_stage")
def select_stage(body: StageIn):
    uid = body.user_id or uuid.uuid4().hex[:8]
    p = _store.load(uid)
    p.stage = body.stage
    _store.save(p)
    return {"user_id": uid, "stage": body.stage,
            "stage_name": config.stage_name(body.stage),
            "profile": _profile_summary(p)}


@app.post("/api/book")
def book(body: BookIn):
    if not kb.get_module(body.module_id):
        raise HTTPException(status_code=404, detail="学习模块不存在")
    t0 = _time.time()
    from core.multimodal import picture_book
    res = picture_book.generate_picture_book(body.module_id, body.stage,
                                             focus_point=body.point,
                                             textbook_id=body.textbook_id or kb.DEFAULT_TEXTBOOK)
    _tick("book", t0, ok=("path" in res))
    if "path" in res:
        res["url"] = f"/outputs/{res['filename']}"
    return res


@app.post("/api/assessment")
def assessment(body: AssessmentIn):
    """前测-后测：phase=pre/post。无 answer 返回该阶段一题；有 answer 判分并记录掌握度。"""
    from core.multimodal import game_exercise
    if not kb.get_module(body.module_id):
        raise HTTPException(status_code=404, detail="学习模块不存在")
    uid = body.user_id or uuid.uuid4().hex
    p = _manager.store.load(uid)
    if body.stage:
        p.stage = body.stage
    tb = body.textbook_id or getattr(p, "textbook", kb.DEFAULT_TEXTBOOK)
    variant = 0 if body.phase == "pre" else 1
    qs = game_exercise.generate_quiz(body.module_id, body.stage, count=1, llm=None,
                                     textbook_id=tb, variant=variant)
    if not qs:
        return {"error": "该章节暂无测试题", "ok": False}
    q = qs[0]
    if body.answer is None:
        already = p.assessments.get(body.module_id, {}).get(body.phase) is not None
        return {"ok": True, "user_id": uid, "phase": body.phase, "id": q["id"], "question": q["question"],
                "options": q.get("options", []), "hint": q.get("hint", ""),
                "title": (kb.get_module(body.module_id) or {}).get("title", body.module_id),
                "already": already}
    # 提交作答 → 判分并记录
    ok = str(body.answer).strip() == str(q["answer"]).strip()
    score = 100 if ok else 0
    p.record_assessment(body.module_id, body.phase, score)
    _manager.store.save(p)
    gain = p.mastery_gain(body.module_id)
    return {"ok": True, "user_id": uid, "score": score, "correct": ok, "phase": body.phase,
            "pre": gain["pre"] if gain else None, "post": gain["post"] if gain else None,
            "gain": (gain["post"] - gain["pre"]) if (gain and gain["post"] is not None
                                                      and gain["pre"] is not None) else None}


@app.get("/api/assessments")
def assessments(user_id: ExistingUserId):
    """全部章节的前测-后测掌握度提升曲线（供“我的学习”可视化）。"""
    p = _manager.store.load(user_id)
    rows = []
    for mid, a in (p.assessments or {}).items():
        rows.append({"module_id": mid, "title": (kb.get_module(mid) or {}).get("title", mid),
                     "pre": a.get("pre"), "post": a.get("post"), "ts": a.get("ts")})
    return {"assessments": rows}


@app.post("/api/run_code")
def run_code(body: RunIn):
    """Public portfolio builds never execute visitor-supplied programs."""
    raise HTTPException(status_code=403, detail="作品展示版不提供服务器代码执行，请在本地 Python 环境完成练习。")


@app.get("/healthz")
def healthz():
    return {"status": "ok", "mode": config.LLM_PROVIDER, "service": "k12"}


@app.get("/api/next")
def next_unit_api(stage: StageId | None = None, user_id: UserId = ""):
    st = stage or config.DEFAULT_STAGE
    uid = user_id or "default"
    p = _store.load(uid)
    comp = list(getattr(p, "mastered", set()) or set())
    nxt = stage_engine.next_unit(st, comp)
    return {"stage": st, "next": nxt,
            "profile": _profile_summary(p)}


@app.get("/api/learn_plan")
def learn_plan(stage: StageId | None = None, user_id: UserId = ""):
    """自动匹配：返回该学段对应的知识库侧重、交互方式、难度梯度与推荐章节。"""
    st = stage or config.DEFAULT_STAGE
    p = _store.load(user_id or "default")
    prof = stage_engine.stage_profile(st)
    focus = _FOCUS.get(st, _FOCUS["L2"])
    diff = _DIFF_LABEL.get(st, ("1~2", "入门"))
    nxt = stage_engine.next_unit(st, list(getattr(p, "mastered", set()) or set()))
    return {"stage": st, "stage_name": prof["name"],
            "focus_tags": focus["tags"], "focus_desc": focus["desc"],
            "difficulty": {"range": diff[0], "label": diff[1]},
            "rec_activity": focus["act"], "act_tab": focus["act_tab"],
            "style": prof["style"][:60], "next": nxt}


@app.get("/api/profile")
def profile(user_id: ExistingUserId):
    p = _store.load(user_id)
    return {"user_id": user_id, "profile": _profile_summary(p)}


@app.get("/api/recommend")
def recommend(user_id: ExistingUserId):
    p = _store.load(user_id)
    return {"user_id": user_id, "recommendations": p.get_recommendations(3),
            "weak_modules": p.weak_modules()}


@app.get("/api/guide/proactive")
def proactive(user_id: ExistingUserId):
    return _manager.proactive_guide(user_id)


@app.post("/api/explain_image")
async def explain_image(stage: StageId = "L2", user_id: UserId = "", question: str = "", file: UploadFile = File(...)):
    t0 = _time.time()
    from core.multimodal import image_explain
    ext = (file.filename or "img.png").split(".")[-1] or "png"
    save_dir = config.DATA_DIR / "uploads"
    save_dir.mkdir(parents=True, exist_ok=True)
    path = save_dir / f"{uuid.uuid4().hex}.{ext}"
    content = await file.read()
    MAX_SIZE = 10 * 1024 * 1024
    if len(content) > MAX_SIZE:
        return {"ok": False, "error": f"图片过大（{len(content)//1024}KB），请控制在 10MB 以内。"}
    ALLOWED = {"png", "jpg", "jpeg", "gif", "bmp", "webp"}
    if ext.lower() not in ALLOWED:
        return {"ok": False, "error": f"不支持的图片格式 {ext}，请使用 PNG/JPG/GIF/WEBP。"}
    path.write_bytes(content)
    p = _store.load(user_id) if user_id else None
    uid = user_id or uuid.uuid4().hex[:8]
    if p:
        p.stage = stage
        _store.save(p)
    res = image_explain.explain_image(str(path), stage, llm=_backend, question=question.strip())
    res["user_id"] = uid
    res["image_path"] = f"/api/image/{path.name}"
    _tick("explain_image", t0, ok=bool(res.get("text") or res.get("answer")))
    return res


@app.get("/api/image/{fname}")
def get_image(fname: str):
    """安全地返回用户上传的图片（只允许 uploads 目录内的文件）。"""
    from pathlib import Path as _P
    safe = _P(str(config.DATA_DIR)) / "uploads" / fname
    safe = safe.resolve()
    if not safe.exists() or not str(safe).endswith(fname):
        return {"error": "图片不存在", "ok": False}
    return FileResponse(str(safe))


def _profile_summary(p) -> dict:
    return {
        "stage": p.stage, "stage_name": config.stage_name(p.stage),
        "mastered": p.mastered, "weak": p.weak_modules(),
        "history_count": len(p.history),
        "difficulty_map": p.difficulty_map,
        "interests": p.interests,
        "textbook": p.textbook,
        "textbook_name": kb.TEXTBOOKS.get(getattr(p, "textbook", ""), {}).get("name", ""),
        "handoff": p.handoff,
        "current_module": p.current_module,
    }
