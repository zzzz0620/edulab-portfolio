"""一次性脚本：把教材分块 + 图谱知识点转成向量，存 rag_store/vector_store.json。

运行：D:/python/python.exe build_vector_store.py
"""
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mysystem.settings")
import django

django.setup()

from knowledge.vector_retriever import embed_texts
from knowledge.neo4j_client import Neo4jKnowledgeGraph

COURSE_ID = "course_计算机组成原理"
MAX_TEXT_LEN = 400  # 参与 embedding 的文本截断长度（控制成本；原文仍完整保留）


def main():
    items = []

    # 1. 教材分块
    chunks_path = os.path.join("rag_store", "chunks.json")
    chunks = []
    if os.path.exists(chunks_path):
        with open(chunks_path, encoding="utf-8") as f:
            chunks = json.load(f)
    for c in chunks:
        if isinstance(c, str) and c.strip():
            items.append({"type": "chunk", "name": "教材原文", "content": c.strip(), "text": c.strip()[:MAX_TEXT_LEN]})
    print(f"教材分块：{len(chunks)} 条")

    # 2. 图谱知识点
    kps = []
    db = Neo4jKnowledgeGraph()
    try:
        with db.driver.session() as s:
            rows = s.run(
                "MATCH (c:Course {course_id:$cid})-[:CONTAINS*]->(kp:KnowledgePoint) "
                "RETURN kp.kp_name AS name, kp.content AS content",
                cid=COURSE_ID,
            )
            kps = [{"name": r["name"], "content": r["content"] or ""} for r in rows]
    except Exception as e:
        print(f"⚠️ 读取知识点失败：{e}")
    finally:
        db.close()
    for kp in kps:
        text = (kp["name"] + "\n" + kp["content"]).strip()
        items.append({"type": "kp", "name": kp["name"], "content": kp["content"], "text": text[:MAX_TEXT_LEN]})
    print(f"知识点：{len(kps)} 条")

    print(f"共 {len(items)} 条待向量化，开始 embedding ...")
    vectors = embed_texts([it["text"] for it in items], batch_size=10)
    if not vectors or len(vectors) != len(items):
        print("❌ embedding 失败或数量不匹配，请检查 API key / 网络")
        sys.exit(1)

    for it, v in zip(items, vectors):
        it["vector"] = v
        it.pop("text", None)

    out_path = os.path.join("rag_store", "vector_store.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False)
    print(f"✅ 已保存 {len(items)} 条向量到 {out_path}")


if __name__ == "__main__":
    main()
