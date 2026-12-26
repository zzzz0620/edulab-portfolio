"""教材原文 BM25 检索器（纯 Python 实现，零额外依赖）。

读取 rag_store/chunks.json（由 rag_builder.py 生成的教材分块），用 jieba 分词
做 Okapi BM25 打分，返回与问题最相关的教材原文片段。作为知识图谱关键词检索的
语义补充，接入问答的混合检索链路。

设计要点：
- 只用标准库 math/json + 已安装的 jieba，避免引入 numpy / rank_bm25 / chromadb
  （这些在 Python 3.14 下安装不可靠）。
- 首次调用才加载并分词（懒加载 + 缓存），避免拖慢 Django 启动。
- 语料缺失、分词异常等一律返回空列表，绝不向上抛错影响主链路。
"""
import json
import math
import os

# 语料缓存：chunks=原文列表, tokens=分词后语料, idf=逆文档频率, avgdl=平均文档长度
_CACHE = {"chunks": None, "tokens": None, "idf": None, "avgdl": None}

_K1 = 1.5   # BM25 词频饱和参数
_B = 0.75   # BM25 长度归一化参数


def _chunks_path():
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "rag_store", "chunks.json")


def _tokenize(text, for_search=False):
    import jieba
    if for_search:
        words = jieba.cut_for_search(text)
    else:
        words = jieba.cut(text)
    return [w for w in words if w.strip()]


def _load():
    if _CACHE["chunks"] is not None:
        return _CACHE

    chunks = []
    try:
        with open(_chunks_path(), encoding="utf-8") as f:
            chunks = json.load(f)
        chunks = [c for c in chunks if isinstance(c, str) and c.strip()]
    except Exception:
        chunks = []

    if not chunks:
        _CACHE.update({"chunks": [], "tokens": [], "idf": {}, "avgdl": 0.0})
        return _CACHE

    tokens = [_tokenize(ch) for ch in chunks]

    # 文档频率 df：词出现在多少个分块中
    df = {}
    for toks in tokens:
        for w in set(toks):
            df[w] = df.get(w, 0) + 1

    n = len(chunks)
    idf = {w: math.log(1.0 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}
    avgdl = sum(len(t) for t in tokens) / n

    _CACHE.update({"chunks": chunks, "tokens": tokens, "idf": idf, "avgdl": avgdl})
    return _CACHE


def bm25_retrieve(question, top_k=3):
    """返回与问题最相关的教材原文片段列表（字符串），按相关度降序。

    question: 学生问题
    top_k:    最多返回条数
    """
    c = _load()
    chunks, tokens, idf, avgdl = c["chunks"], c["tokens"], c["idf"], c["avgdl"]
    if not chunks:
        return []

    q_toks = _tokenize(question, for_search=True)

    scored = []
    for i, toks in enumerate(tokens):
        dl = len(toks)
        tf = {}
        for w in toks:
            tf[w] = tf.get(w, 0) + 1
        score = 0.0
        for q in q_toks:
            if q not in idf:
                continue
            f = tf.get(q, 0)
            if f == 0:
                continue
            denom = f + _K1 * (1.0 - _B + _B * dl / avgdl) if avgdl else f + _K1
            score += idf[q] * (f * (_K1 + 1.0)) / denom
        if score > 0:
            scored.append((score, i))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [chunks[i] for _, i in scored[:top_k]]
