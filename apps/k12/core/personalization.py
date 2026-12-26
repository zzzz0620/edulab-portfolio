"""
personalization.py —— 个性化学习闭环
学习行为记录 → 错题本 → 降难度 → 推荐（get_personalized_recommendations）

数据以 JSON 持久化到 data/user_profiles/<user_id>.json，
驱动“自适应学习闭环”，对应赛题“个性化学习路径”与教育适配性评分。
"""
from __future__ import annotations
import json
import re
import time
import uuid
import threading
from pathlib import Path

import config
from core import stage_engine
from core.knowledge import k12_ai_knowledge as kb


def _now() -> float:
    return time.time()


class StudentProfile:
    def __init__(self, user_id: str, stage: str = config.DEFAULT_STAGE):
        self.user_id = user_id
        self.stage = stage
        self.interests: list[str] = []          # 兴趣模块 id
        self.history: list[dict] = []            # 学习行为记录
        self.wrong_book: list[dict] = []         # 错题本
        self.mastered: list[str] = []            # 已掌握模块
        self.difficulty_map: dict[str, int] = {}  # 模块级难度
        self.difficulty_trail: list[dict] = []    # 难度梯度证据链（每次练习轨迹）
        self.handoff: dict | None = None          # 四老师转诊便签（共享记忆）
        self.textbook: str = kb.DEFAULT_TEXTBOOK  # 所选教材（赛题"选择…或教材"）
        self.current_module: str | None = None
        self.assessments: dict[str, dict] = {}    # 前测-后测掌握度证据链 {module_id: {pre, post, ts}}
        self.created_at = _now()

    # ---------------- 记录 ----------------
    def record_interaction(self, module_id: str, interaction: str, payload: str = ""):
        self.history.append({"module_id": module_id, "interaction": interaction,
                             "payload": payload[:80], "ts": _now()})
        if module_id and module_id not in self.interests:
            self.interests.append(module_id)

    def record_assessment(self, module_id: str, phase: str, score: int):
        """记录某章节一次前测(pre)或后测(post)掌握度(0-100)，用于绘制学习提升曲线。"""
        a = self.assessments.setdefault(module_id, {"pre": None, "post": None, "ts": _now()})
        a[phase] = score
        a["ts"] = _now()
        self.record_interaction(module_id, f"assessment_{phase}", f"score={score}")

    def mastery_gain(self, module_id: str) -> dict | None:
        """返回该章节前测→后测的提升（无后测时用 pre 自身作为起点对比）。"""
        a = self.assessments.get(module_id)
        if not a:
            return None
        return {"module_id": module_id,
                "pre": a.get("pre"), "post": a.get("post"),
                "ts": a.get("ts")}

    def record_quiz(self, module_id: str, grade: dict):
        """记录一次练习批改结果：更新错题本、掌握度、模块难度与难度轨迹。"""
        acc = grade.get("score", 0) / 100.0
        # 错题本：把答错的题加入
        for d in grade.get("details", []):
            if not d["ok"]:
                self.wrong_book.append({
                    "question_id": d["id"], "module_id": module_id,
                    "feedback": d.get("feedback", ""), "ts": _now()})
        # 掌握度：正确率足够则计入掌握
        if acc >= 0.9 and module_id not in self.mastered:
            self.mastered.append(module_id)
        # 模块难度随表现调整（降难度）
        new_diff = grade.get("suggested_difficulty",
            stage_engine.adjust_difficulty(self.stage, acc))
        self.difficulty_map[module_id] = new_diff
        # 难度梯度证据链：记录每一次练习的难度、正确率、星级、时间，可回放"难度轨迹"
        self.difficulty_trail.append({
            "module_id": module_id, "title": (kb.get_module(module_id) or {}).get("title", module_id),
            "stage": self.stage, "difficulty": new_diff, "score": grade.get("score", 0),
            "stars": grade.get("stars", 0), "ts": _now()})
        self.record_interaction(module_id, "game_exercise",
                                f"score={grade.get('score')}")

    # ---------------- 推荐 ----------------
    def weak_modules(self) -> list[str]:
        ids = [w["module_id"] for w in self.wrong_book if w.get("module_id")]
        return list(dict.fromkeys(ids))

    # ---------------- 四老师共享记忆（转诊便签） ----------------
    def set_handoff(self, handoff: dict | None):
        """由诊断/任一老师写下转诊便签，下一老师读取后针对性接诊，形成可演示的协作链。"""
        self.handoff = handoff

    def clear_handoff(self):
        self.handoff = None

    # ---------------- 兴趣偏好建模 ----------------
    def set_interests(self, interests: list[str]):
        """显式兴趣标签：前端可选兴趣，融入推荐。"""
        valid = [i for i in interests if kb.get_module(i)]
        for i in valid:
            if i not in self.interests:
                self.interests.append(i)

    def get_recommendations(self, top_k: int = 3) -> list[dict]:
        """get_personalized_recommendations：错题降难度复习 → 兴趣扩展 → 学习路径续学。"""
        recs: list[dict] = []
        seen = set()
        # 1) 错题本薄弱模块 → 降难度重学
        for mid in self.weak_modules():
            if len(recs) >= top_k:
                break
            if mid in seen:
                continue
            m = kb.get_module(mid)
            seen.add(mid)
            recs.append({
                "type": "relearn", "module_id": mid, "title": m["title"],
                "icon": m.get("icon", ""), "reason": "错题本显示这块还不够熟，已为你降低难度，重新巩固。",
                "difficulty": self.difficulty_map.get(mid, 2), "priority": 1})
        # 2) 兴趣扩展
        for mid in list(dict.fromkeys(self.interests)):
            if len(recs) >= top_k:
                break
            if mid in seen:
                continue
            m = kb.get_module(mid)
            seen.add(mid)
            recs.append({"type": "interest", "module_id": mid, "title": m["title"],
                         "icon": m.get("icon", ""), "reason": "根据你的学习兴趣推荐拓展。",
                         "difficulty": stage_engine.stage_profile(self.stage)["difficulty_range"][0],
                         "priority": 2})
        # 3) 学习路径续学（未掌握的下一个章节）
        path = kb.learning_path(self.stage)
        for mid in path:
            if len(recs) >= top_k:
                break
            if mid in seen or mid in self.mastered:
                continue
            m = kb.get_module(mid)
            seen.add(mid)
            recs.append({"type": "next", "module_id": mid, "title": m["title"],
                         "icon": m.get("icon", ""), "reason": "按你的学习路径，推荐继续学习这一章。",
                         "difficulty": stage_engine.stage_profile(self.stage)["difficulty_range"][0],
                         "priority": 3})
        return recs

    def next_guide(self):
        """导学老师主动发起：返回建议学习的下一章。"""
        return stage_engine.next_unit(self.stage, self.mastered)


# ---------------------------------------------------------------------------
# 档案管理器（加载/保存）
# ---------------------------------------------------------------------------
class ProfileStore:
    def __init__(self, dir_path=None):
        self.dir = Path(dir_path or config.USER_PROFILE_DIR)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, StudentProfile] = {}
        self._lock = threading.Lock()   # 防止并发写损坏档案

    def _path(self, user_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id):
            raise ValueError("Invalid learner identifier")
        return self.dir / f"{user_id}.json"

    def load(self, user_id: str) -> StudentProfile:
        p = self._cache.get(user_id)
        if p:
            return p
        f = self._path(user_id)
        if f.exists():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                p = StudentProfile(data["user_id"], data.get("stage", config.DEFAULT_STAGE))
                for k in ("interests", "history", "wrong_book", "mastered",
                          "difficulty_map", "difficulty_trail", "handoff",
                          "textbook", "current_module", "assessments"):
                    if k in data:
                        setattr(p, k, data[k])
            except Exception:
                # 档案损坏（并发写/断电）：备份坏文件，重建档案，避免整个请求 500。
                try:
                    f.rename(str(f) + f".corrupt_{int(time.time())}")
                except Exception:
                    pass
                p = StudentProfile(user_id)
        else:
            p = StudentProfile(user_id)
        self._cache[user_id] = p
        return p

    def save(self, p: StudentProfile):
        data = {k: getattr(p, k) for k in (
            "user_id", "stage", "interests", "history", "wrong_book",
            "mastered", "difficulty_map", "difficulty_trail", "handoff",
            "textbook", "current_module", "assessments", "created_at")}
        with self._lock:
            tmp = self._path(p.user_id).with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str),
                           encoding="utf-8")
            tmp.replace(self._path(p.user_id))   # 原子替换，避免半写损坏
        self._cache[p.user_id] = p

    def update(self, user_id: str, **fields):
        p = self.load(user_id)
        for k, v in fields.items():
            if hasattr(p, k):
                setattr(p, k, v)
        self.save(p)
        return p


# 全局单例
_store: ProfileStore | None = None


def get_store() -> ProfileStore:
    global _store
    if _store is None:
        _store = ProfileStore()
    return _store