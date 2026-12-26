"""云端 embedding 向量检索器（阿里云百炼 text-embedding-v3）。

把教材分块 / 图谱知识点用 embedding API 转成 1024 维向量，存到
rag_store/vector_store.json；查询时把问题也转成向量，用余弦相似度
召回最相关的条目，作为关键词检索（Neo4j / BM25）的语义补充。

零新依赖：requests（已装）调 API，纯 Python 算余弦。
"""
import json
import math
import os
import time

import requests
from django.conf import settings

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_VSTORE_PATH = os.path.join(_BASE_DIR, "rag_store", "vector_store.json")

# 首次查询才从磁盘加载向量库并缓存，避免拖慢启动
_CACHE = {"items": None}


def _embed_batch(texts):
    """把一批文本转成向量，返回 [[float, ...], ...]；失败返回 None。"""
    api_key = getattr(settings, "EMBEDDING_API_KEY", "")
    base_url = getattr(settings, "EMBEDDING_BASE_URL", "")
    model = getattr(settings, "EMBEDDING_MODEL", "text-embedding-v3")
    if not api_key or not base_url:
        return None
    try:
        r = requests.post(
            base_url,
            headers={"Authorization": "Bearer " + api_key},
            json={"model": model, "input": texts},
            timeout=60,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        # DashScope 返回顺序与 input 一致
        return [d["embedding"] for d in data.get("data", [])]
    except Exception:
        return None


def embed_texts(texts, batch_size=10):
    """返回与 texts 等长的向量列表；任一批次硬失败则返回空列表。"""
    if not texts:
        return []
    vectors = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        ok = False
        for _ in range(3):
            v = _embed_batch(batch)
            if v and len(v) == len(batch):
                vectors.extend(v)
                ok = True
                break
            time.sleep(1.0)
        if not ok:
            return []
    return vectors


def _cosine(a, b):
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def load_items():
    """加载向量库（带缓存），返回 [{type,name,content,vector}, ...]。"""
    if _CACHE["items"] is not None:
        return _CACHE["items"]
    items = []
    try:
        with open(_VSTORE_PATH, encoding="utf-8") as f:
            items = json.load(f)
    except Exception:
        items = []
    _CACHE["items"] = items
    return items


def vector_search(query, top_k=5):
    """语义检索：返回最相关条目 [{'name','content','type','score'}]，按相似度降序。"""
    items = load_items()
    if not items:
        return []
    qv = embed_texts([query])
    if not qv:
        return []
    qv = qv[0]
    scored = []
    for it in items:
        v = it.get("vector")
        if not v:
            continue
        scored.append((_cosine(qv, v), it))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "name": it.get("name", "教材原文"),
            "content": it.get("content", ""),
            "type": it.get("type", "chunk"),
            "score": round(s, 4),
        }
        for s, it in scored[:top_k]
    ]
