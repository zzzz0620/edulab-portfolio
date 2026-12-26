"""
dialogue_qa.py —— ① 对话问答

流程：关键词检索分学段知识库 → 命中章节则按学段讲解作答；
      LLM 可用时交由 LLM 按学段风格回答；未命中则走通用问答。
"""
from __future__ import annotations
import re, math
from collections import Counter

from core.knowledge import k12_ai_knowledge as kb
from core import stage_engine


def _tokenize(text: str) -> list[str]:
    """简单中文分词：按字 bigram + 英文小写词。"""
    text = text.lower()
    tokens = []
    for m in re.finditer(r'[a-z]+', text):
        tokens.append(m.group())
    for i in range(len(text) - 1):
        if text[i].isalpha() and text[i + 1].isalpha():
            tokens.append(text[i:i + 2])
    return tokens


def _tfidf_rank(query: str, docs: list[str], top_k: int = 3) -> list[int]:
    """对候选片段做 TF-IDF 相关性排序，返回 top_k 的索引。纯标准库实现。"""
    if not docs:
        return []
    q_tokens = _tokenize(query)
    doc_tokens = [_tokenize(d) for d in docs]
    df = Counter()
    for dt in doc_tokens:
        df.update(set(dt))
    idf = {t: math.log((len(docs) + 1) / (df[t] + 1)) + 1 for t in df}
    q_tf = Counter(q_tokens)
    scores = []
    for dt in doc_tokens:
        d_tf = Counter(dt)
        s = sum(q_tf.get(t, 0) * d_tf.get(t, 0) * idf.get(t, 1) for t in q_tf)
        scores.append(s)
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    return [i for i in ranked if scores[i] > 0][:top_k]


def _pick_module(question: str, stage: str) -> dict | None:
    """按“最长命中关键词”检索章节，避免‘机器’误伤‘机器学习’这类短词匹配。"""
    q = question.lower()
    best, best_len = None, 0
    for m in kb.list_modules(stage):
        for kw in m["keywords"]:
            if kw and kw.lower() in q:
                if len(kw) > best_len:
                    best, best_len = m, len(kw)
        # 标题命中优先
        if m["title"].lower() in q:
            return m
    if best:
        return best
    hits = kb.search_modules(question, stage)
    return hits[0] if hits else None


def _rag_context(question: str, stage: str, module: dict | None,
                 textbook_id: str | None = None, profile=None) -> tuple[str, list[str]]:
    """轻量 RAG：候选片段池 → TF-IDF 重排取 top-k → 叠加学生画像上下文 → 返回(文本, 出处)。"""
    candidates: list[tuple[str, str]] = []
    if module:
        c = kb.get_stage_content(module["module_id"], stage, textbook_id)
        if c:
            candidates.append((module["title"],
                               f"[{module['title']}] {c['讲解']}（示例：{c['示例']}）"))
        for rid in module.get("related", [])[:4]:
            rm = kb.get_module(rid)
            rc = kb.get_stage_content(rid, stage, textbook_id)
            if rm and rc:
                candidates.append((rm["title"], f"[{rm['title']}] {rc['讲解'][:200]}"))
    for rm in kb.search_modules(question, stage)[:3]:
        if rm and (not module or rm["module_id"] != module["module_id"]):
            rc = kb.get_stage_content(rm["module_id"], stage, textbook_id)
            if rc:
                candidates.append((rm["title"], f"[{rm['title']}] {rc['讲解'][:200]}"))

    if len(candidates) > 1:
        docs = [c[1] for c in candidates]
        top_idx = _tfidf_rank(question, docs, top_k=3)
        if top_idx:
            candidates = [candidates[i] for i in top_idx]

    parts: list[str] = []
    sources: list[str] = []
    for title, text in candidates:
        parts.append(text)
        if title not in sources:
            sources.append(title)

    if profile is not None:
        weak = getattr(profile, "weak_modules", None)
        weaks = [w for w in (weak() if callable(weak) else []) if w] or []
        mastered = list(getattr(profile, "mastered", None) or [])
        interests = list(getattr(profile, "interests", None) or [])
        ctx = []
        if weaks:
            ctx.append("该生在这些章节还有薄弱点，请重点讲透并给例子：" + "、".join(weaks[:3]))
        if mastered:
            ctx.append("该生已掌握：" + "、".join(mastered[:3]) + "，可适当进阶。")
        if interests:
            ctx.append("该生感兴趣：" + "、".join(interests[:3]) + "，可多结合这些场景举例。")
        if ctx:
            parts.append("（学生画像：\n" + "\n".join(ctx) + "）")

    return ("\n".join(parts), sources)


def answer(question: str, stage: str, llm=None, module_id: str | None = None,
           textbook_id: str | None = None, profile=None) -> dict:
    """返回带学段风格的问答结果（轻量 RAG：知识库多来源检索 + 学生档案上下文 + 带出处）。"""
    question = (question or "").strip()
    module = kb.get_module(module_id) if module_id else _pick_module(question, stage)
    rag, sources = _rag_context(question, stage, module, textbook_id, profile)
    base = {
        "question": question,
        "stage": stage,
        "stage_name": stage_engine.stage_profile(stage)["name"],
        "textbook": kb.textbook_name(textbook_id),
        "module_id": module["module_id"] if module else None,
        "title": module["title"] if module else None,
        "answer": "",
        "mode": "dialogue",
        "sources": list(dict.fromkeys(sources)),   # 回答出处（RAG 证据）
    }
    if llm is not None and llm.available():
        sys_p = stage_engine.build_system_prompt(stage, module["module_id"] if module else None, textbook_id)
        user_p = f"{question}\n\n【检索到的知识片段（请据此作答，可引用出处）】\n{rag}" if rag else question
        ans = llm.chat([{"role": "system", "content": sys_p},
                        {"role": "user", "content": user_p}])
        base["answer"] = ans
        base["llm"] = True
        return base

    # 离线模式：用知识库的学段讲解作答
    if module:
        content = stage_engine.explain(module["module_id"], stage, textbook_id=textbook_id)
        ans = f"{content['讲解']}\n\n举个例子：{content['示例']}"
        if content.get("难度"):
            ans += f"\n（这道知识点适合你当前学段，难度：{'★' * content['难度']}）"
        base["answer"] = ans
    else:
        base["answer"] = (
            f"这个提问我暂时没有在通识课里找到对应章节。你可以换一种问法，"
            f"比如：‘什么是机器学习’‘神经网络是什么’‘怎么用Python打印你好’等。")
    base["llm"] = False
    return base