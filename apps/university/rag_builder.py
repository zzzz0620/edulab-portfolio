import os
import json
import pickle
import re
import jieba # type: ignore
from rank_bm25 import BM25Okapi # type: ignore

# ============================================================
# 配置参数
# ============================================================
CHUNK_SIZE = 500          # 每个分块的最大字符数
CHUNK_OVERLAP = 100       # 分块之间的重叠字符数
USE_VECTOR = True        # ⭐ 设为 False，不构建向量索引（只建 BM25）

# ============================================================
# 自定义递归分块器（与原来一样）
# ============================================================
def recursive_split_text(text, chunk_size=500, chunk_overlap=100):
    """基于优先级分隔符的递归文本分块"""
    if not text or len(text) <= chunk_size:
        return [text] if text else []

    separators = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]
    sentence_pattern = r'(?<=[。！？])'
    raw_sentences = re.split(sentence_pattern, text)
    raw_sentences = [s.strip() for s in raw_sentences if s.strip()]

    chunks = []
    current_chunk = ""

    for sent in raw_sentences:
        if len(sent) > chunk_size:
            if " " in sent:
                parts = sent.split(" ")
            else:
                parts = list(sent)
            temp = ""
            for part in parts:
                if len(temp) + len(part) <= chunk_size:
                    temp += part
                else:
                    if temp:
                        chunks.append(temp)
                    overlap_text = temp[-chunk_overlap:] if len(temp) > chunk_overlap else temp
                    temp = overlap_text + part
            if temp:
                chunks.append(temp)
            continue

        if len(current_chunk) + len(sent) <= chunk_size:
            current_chunk += sent
        else:
            if current_chunk:
                chunks.append(current_chunk)
            overlap_text = current_chunk[-chunk_overlap:] if len(current_chunk) > chunk_overlap else current_chunk
            current_chunk = overlap_text + sent

    if current_chunk:
        chunks.append(current_chunk)

    final_chunks = []
    for chunk in chunks:
        if len(chunk) <= chunk_size:
            final_chunks.append(chunk)
        else:
            step = chunk_size - chunk_overlap
            for i in range(0, len(chunk), step):
                sub = chunk[i:i + chunk_size]
                if sub:
                    final_chunks.append(sub)
    return final_chunks

def safe_read_text(file_path):
    encodings = ["utf-8", "gbk", "gb2312", "utf-16", "ansi"]
    for enc in encodings:
        try:
            with open(file_path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, FileNotFoundError):
            continue
    print("❌ 文件编码无法识别！请用记事本另存为 UTF-8 格式")
    return ""

def build_rag(textbook_path="extracted_chapter.txt"):
    print("=" * 60)
    print("🚀 开始构建 RAG 索引 (仅 BM25，无向量模型)")
    print("=" * 60)

    if not os.path.exists(textbook_path):
        print(f"❌ 未找到文件: {textbook_path}")
        return

    text = safe_read_text(textbook_path)
    if not text or len(text) < 100:
        print("❌ 文本内容为空或太短")
        return
    print(f"📖 原始文本长度: {len(text)} 字符")

    print(f"✂️ 正在分块 (chunk_size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})...")
    chunks = recursive_split_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
    print(f"✅ 切分为 {len(chunks)} 个语义块")

    # ---------- 构建 BM25 关键词索引 ----------
    print("🔄 构建 BM25 关键词索引（中文分词）...")
    tokenized_chunks = [list(jieba.cut(chunk)) for chunk in chunks]
    bm25 = BM25Okapi(tokenized_chunks)

    os.makedirs("./rag_store", exist_ok=True)
    with open("./rag_store/bm25_index.pkl", "wb") as f:
        pickle.dump({"chunks": chunks, "bm25": bm25}, f)

    with open("./rag_store/chunks.json", "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

    print(f"✅ BM25 索引已保存 (共 {len(chunks)} 条)")

    # 如果不需要向量，直接结束
    if not USE_VECTOR:
        print("=" * 60)
        print("🎉 RAG 索引构建完成（仅 BM25）！")
        print("📂 存储路径: ./rag_store/")
        return

    # ---------- 以下为向量部分（默认跳过） ----------
    print("🔄 加载向量模型（此步骤可能耗时，且需联网下载）...")
    try:
        from sentence_transformers import SentenceTransformer
        import chromadb
        EMBED_MODEL_NAME = 'paraphrase-multilingual-MiniLM-L12-v2'
        model = SentenceTransformer(EMBED_MODEL_NAME)
        print("🔄 正在生成向量嵌入...")
        embeddings = model.encode(chunks, show_progress_bar=True).tolist()

        chroma_client = chromadb.PersistentClient(path="./chroma_db")
        try:
            chroma_client.delete_collection("textbook")
        except:
            pass
        collection = chroma_client.create_collection("textbook")

        batch_size = 100
        for i in range(0, len(chunks), batch_size):
            batch_chunks = chunks[i:i+batch_size]
            batch_embeds = embeddings[i:i+batch_size]
            collection.add(
                ids=[f"chunk_{j}" for j in range(i, i + len(batch_chunks))],
                documents=batch_chunks,
                embeddings=batch_embeds
            )
        print(f"✅ 向量索引已存入 ChromaDB (共 {len(chunks)} 条)")
        print("=" * 60)
        print("🎉 RAG 索引构建完成（含向量）！")
        print("📂 存储路径: ./chroma_db 和 ./rag_store/")
    except Exception as e:
        print(f"⚠️ 向量索引构建失败: {e}")
        print("   但 BM25 索引已成功，app.py 将使用 BM25 正常工作。")

if __name__ == "__main__":
    build_rag("computer_org_cleaned.txt")   # 先用计算机组成原理这本测试