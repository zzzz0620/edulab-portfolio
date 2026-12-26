"""
game_exercise.py —— ④ 游戏化练习 + AI 批改
知识点讲解后自动生成趣味小测验/小游戏（选择题、判断题、闯关计星），
支持自动批改、逐题反馈与薄弱点诊断；诊断结果交给个性化闭环。

批改含规则判定 + （LLM 可用时）生成针对性解析，兼顾速度与质量。
"""
from __future__ import annotations

import random

import config
from core.knowledge import k12_ai_knowledge as kb
from core import stage_engine


def _variant_quiz(q: dict, variant: int = 0) -> dict:
    """根据 variant 对题目做等价变体：打乱选项顺序并更新 answer 下标。"""
    opts = list(q.get("options", []))
    ans = q.get("answer", 0)
    if variant > 0 and len(opts) >= 2 and isinstance(ans, int) and 0 <= ans < len(opts):
        correct_text = opts[ans]
        rng = random.Random(42 + variant * 7)
        indices = list(range(len(opts)))
        rng.shuffle(indices)
        new_opts = [opts[i] for i in indices]
        new_ans = new_opts.index(correct_text) if correct_text in new_opts else ans
        return {**q, "options": new_opts, "answer": new_ans}
    return q


def _kb_quiz(module_id: str, stage: str, textbook_id: str | None = None,
             variant: int = 0) -> dict | None:
    content = kb.get_stage_content(module_id, stage, textbook_id)
    q = content.get("quiz") if content else None
    if q and variant > 0:
        return _variant_quiz(q, variant)
    return q


def generate_quiz(module_id: str, stage: str, count: int = 3, llm=None,
                  textbook_id: str | None = None, variant: int = 0) -> list[dict]:
    """生成游戏化题目。LLM 可用时一次生成一整套多样分学段的题；否则退回知识库题兜底。"""
    items: list[dict] = []
    m = kb.get_module(module_id)
    content = kb.get_stage_content(module_id, stage, textbook_id)
    stage_name = stage_engine.stage_profile(stage)["name"]
    tb_name = kb.textbook_name(textbook_id)
    tb_view = kb.textbook_content(module_id, textbook_id)

    # 1) LLM 一次生成 count 道多样、分学段的题
    if llm and llm.available() and count > 0:
        sys_p = (
            "你是K12人工智能通识课的命题老师。请围绕指定主题，生成" + str(count) +
            "道彼此不同、覆盖该主题不同知识点的选择题。难度与表达必须匹配学段："
            "小学低年级要简单生活化，小学高年级略抽象，初中可涉及概念，高中可涉及原理与辨析。"
            "每道题有且只有一个正确答案，干扰项合理但明确错误，提示要有教学价值。"
            "只输出JSON对象（不要任何其他文字）："
            '{"questions":[{"question":"…","options":["…","…","…","…"],"answer":0,"hint":"…"}]}'
            "，answer是正确选项下标(0-3)。")
        user_p = ("主题：" + m['title'] + "；学段：" + stage_name +
                  ("；教材：" + tb_name if tb_name else "") +
                  "；教材知识视角：" + (tb_view["view"] if tb_view else "通用通识视角") +
                  "；本章知识点：" + "、".join(m.get("points", [])) +
                  "；参考讲解：" + (content['讲解'][:120] if content else ""))
        try:
            j = llm.chat_json([{"role": "system", "content": sys_p},
                               {"role": "user", "content": user_p}], temperature=0.5)
            qs = j.get("questions") or []
            for i, q in enumerate(qs[:count]):
                opts = (q.get("options") or [])[:4]
                if q.get("question") and len(opts) >= 3:
                    ans = q.get("answer", 0)
                    ans = ans if isinstance(ans, int) and 0 <= ans < len(opts) else 0
                    items.append({"id": f"{module_id}_llm{i}", "type": "select",
                                  "question": q["question"], "options": opts,
                                  "answer": ans, "hint": q.get("hint", ""),
                                  "module_id": module_id, "difficulty": 3, "llm": True})
        except Exception:
            pass

    # 2) 不足则补知识库随堂小练（含教材风格题）
    q = _kb_quiz(module_id, stage, textbook_id, variant=variant)
    if q and len(items) < count:
        items.append({"id": f"{module_id}_kb1_v{variant}", "type": q.get("type", "select"),
                      "question": q["question"], "options": q.get("options", []),
                      "answer": q.get("answer"), "hint": q.get("hint", ""),
                      "module_id": module_id, "difficulty": content.get("难度", 2) if content else 2})
    for rel in m.get("related", []):
        if len(items) >= count:
            break
        rq = _kb_quiz(rel, stage, textbook_id, variant=variant)
        if rq:
            items.append({"id": f"{rel}_kb1", "type": rq.get("type", "select"),
                          "question": rq["question"], "options": rq.get("options", []),
                          "answer": rq.get("answer"), "hint": rq.get("hint", ""),
                          "module_id": rel, "difficulty": 2})
    return items[:count]
def grade(module_id: str, stage: str, submissions: list[dict], llm=None,
          textbook_id: str | None = None) -> dict:
    """AI 批改：submissions=[{"id":..,"answer":..},...]。题项按同一生成规则复现。"""
    items = generate_quiz(module_id, stage, count=max(3, len(submissions) or 1), llm=llm,
                          textbook_id=textbook_id)
    by_id = {it["id"]: it for it in items}
    details, correct = [], 0
    for sub in submissions:
        it = by_id.get(sub.get("id"))
        if not it:
            continue
        r = _explain_answer(it, sub.get("answer"))
        details.append(r)
        if r["ok"]:
            correct += 1
    total = max(1, len(details))
    score = round(correct / total * 100)
    suggestion = _suggestion(stage, score)
    max_combo = _combo_of(details)
    stars = round(score / 20)
    return {
        "score": score, "correct": correct, "total": total,
        "details": details, "weak_ids": [d["id"] for d in details if not d["ok"]],
        "suggestion": suggestion,
        "suggested_difficulty": stage_engine.adjust_difficulty(stage, score / 100),
        "stars": stars,
        "max_combo": max_combo,
        "badges": _achievements(score, correct, total, stars, max_combo),
    }


def grade_game(game: dict, submissions: list[dict]) -> dict:
    """针对一次闯关（关卡答案已知）批改，保证题目与关卡严格对应。"""
    levels = game.get("levels", [])
    details, correct = [], 0
    for li, lv in enumerate(levels):
        user_ans = submissions[li]["answer"] if li < len(submissions) else None
        # 排序题：比较排列顺序（数组相等）；选择题：字符串相等
        if lv.get("type") == "sort":
            ok = isinstance(user_ans, list) and user_ans == list(lv.get("answer", []))
            fb = "✅ 顺序完全正确！" if ok else f"❌ 顺序不对，正确顺序是：{' → '.join(str(x) for x in lv.get('answer', []))}"
        else:
            ok = user_ans is not None and str(user_ans).strip() == str(lv["answer"]).strip()
            fb = "✅ 完全正确！" if ok else f"❌ 正确答案是 {lv['answer']}。"
        if not ok and lv.get("hint"):
            fb += f"\n提示：{lv['hint']}"
        details.append({"id": lv.get("id", f"level_{li + 1}"), "ok": ok, "feedback": fb})
        if ok:
            correct += 1
    total = max(1, len(details))
    score = round(correct / total * 100)
    stage = game.get("stage", config.DEFAULT_STAGE)
    suggestion = _suggestion(stage, score)
    max_combo = _combo_of(details)
    stars = round(score / 20)
    return {
        "score": score, "correct": correct, "total": total,
        "details": details, "weak_ids": [d["id"] for d in details if not d["ok"]],
        "suggestion": suggestion,
        "suggested_difficulty": stage_engine.adjust_difficulty(stage, score / 100),
        "stars": stars,
        "max_combo": max_combo,
        "badges": _achievements(score, correct, total, stars, max_combo),
    }


def _suggestion(stage: str, score: float) -> str:
    if score >= 80:
        return "状态很好，可以进入下一章！"
    if score >= 60:
        return "掌握不错，做几道复习题巩固。"
    return "这块还不够熟，我把难度调低，咱们重新学一遍。"


def _achievements(score: int, correct: int, total: int, stars: int, max_combo: int) -> list[str]:
    """游戏化激励：根据成绩颁发成就徽章。"""
    badges = []
    if total >= 1 and correct == total:
        badges.append("🎯 全对通关")
    if stars >= 4:
        badges.append("⭐ 高分学霸")
    if max_combo >= 3:
        badges.append("🔥 连击达人")
    if score >= 80:
        badges.append("🏆 优秀学员")
    if not badges:
        badges.append("🌱 继续加油")
    return badges


def _combo_of(details: list[dict]) -> int:
    combo = max_combo = 0
    for d in details:
        if d.get("ok"):
            combo += 1
            max_combo = max(max_combo, combo)
        else:
            combo = 0
    return max_combo


def _explain_answer(item: dict, user_ans) -> dict:
    ok = (str(user_ans).strip() == str(item["answer"]).strip())
    fb = "✅ 完全正确！" if ok else f"❌ 正确答案是 {item['answer']}。"
    hint = item.get("hint", "")
    if not ok and hint:
        fb += f"\n提示：{hint}"
    return {"id": item["id"], "ok": ok, "feedback": fb}


# ---------------------------------------------------------------------------
# 闯关游戏（游戏化包装）
# ---------------------------------------------------------------------------
# 预置"拖拽排序题"（type=sort）：把步骤排成正确顺序（P1-6 新题型，适合初中/高中）
_SORT_BANK = [
    {"module": "how_machine_learns", "question": "把‘机器学习过程’的步骤排成正确顺序：",
     "order": ["收集并整理数据", "用数据训练模型（让机器找规律）", "用新数据检验模型", "用训练好的模型做预测"],
     "hint": "先有数据，再训练找规律，然后检验，最后才能放心预测。"},
    {"module": "sorting_algorithm", "question": "把‘冒泡排序处理一趟’的步骤排成正确顺序：",
     "order": ["从第一个数开始，比较相邻两个数", "若顺序不对就交换它们", "继续比较下一对相邻数", "把最大的数放到末尾（就位）"],
     "hint": "相邻比较→不对就交换→一路比到尾→最大数就位。"},
    {"module": "programming", "question": "把‘用程序解决一个问题’的步骤排成正确顺序：",
     "order": ["明确要解决的问题", "把问题拆成小步骤（算法设计）", "用代码把步骤写出来", "运行并检查结果，不对就修正"],
     "hint": "先想清楚问题→设计步骤→写代码→运行调试。"},
    {"module": "ai_ethics", "question": "把‘负责任地使用AI’的正确顺序排出来：",
     "order": ["先了解AI能做什么、不能做什么", "检查数据/内容来源是否可靠", "在保护隐私的前提下使用", "对生成内容如实标注并多方核实"],
     "hint": "先了解边界，再核来源，重隐私，最后如实标注。"},
    {"module": "generative_ai", "question": "把‘让AI生成一段内容’的过程排成正确顺序：",
     "order": ["给出清晰的提示词（指令）", "大模型根据上文逐字预测生成", "检查生成结果是否符合要求", "不满足就调整提示词重新生成"],
     "hint": "好提示词→模型逐字预测→检查→不满足就优化提示词。"},
]


def _sort_question(module_id: str, stage: str) -> dict | None:
    """给一个与模块相关的拖拽排序题（无对应则从题库取一条可用的）。"""
    bank = _SORT_BANK if stage in ("L3", "L4") else []
    q = next((b for b in bank if b["module"] == module_id), None) or (
        bank[0] if bank else None)
    if not q:
        return None
    steps = list(q["order"])
    order = list(q["order"])
    import random
    random.shuffle(steps)
    return {"id": f"sort_{module_id}_1", "type": "sort", "question": q["question"],
            "options": steps, "answer": order, "hint": q["hint"],
            "module_id": module_id, "difficulty": 3, "llm": False}


def make_level_game(module_id: str, stage: str, levels: int = 3, llm=None,
                    textbook_id: str | None = None) -> dict:
    """把题目包装成闯关关卡，每关全对=三星。初中/高中混入拖拽排序题（新题型）。"""
    items = generate_quiz(module_id, stage, count=levels, llm=llm, textbook_id=textbook_id)
    # 初中/高中：最后一关替换为拖拽排序题（命中"小游戏式"而非纯测验）
    sq = _sort_question(module_id, stage) if stage in ("L3", "L4") and len(items) >= 2 else None
    if sq:
        items = items[:levels - 1] + [sq]
    levels_out = []
    for i, it in enumerate(items):
        levels_out.append({
            "id": it["id"], "level": i + 1, "title": f"第{i + 1}关", "question": it["question"],
            "options": it.get("options", []), "answer": it["answer"], "hint": it["hint"],
            "max_stars": 3, "type": it.get("type", "select"),
        })
    return {"module_id": module_id, "title": kb.get_module(module_id)["title"],
            "stage": stage, "levels": levels_out, "mode": "game"}