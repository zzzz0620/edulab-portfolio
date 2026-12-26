import os
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"  # 强制使用国内镜像
import json
import pickle
import jieba # type: ignore
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from openai import OpenAI
from dotenv import load_dotenv
import re
from neo4j import GraphDatabase # type: ignore
import chromadb
# from sentence_transformers import SentenceTransformer, CrossEncoder
from contextlib import asynccontextmanager
from preprocess import preprocess_document      # 新增：导入预处理模块
from doc_parser import extract_text_from_file
from config.prompts import (
    EXTRACT_PROMPT_TEMPLATE,
    ASK_PROMPT_TEMPLATE,
    USE_V4_PRO,
    ENABLE_THINKING,
    REASONING_EFFORT,
    TEMPERATURE,
    RAG_RETRIEVAL_COUNT,
    RAG_CANDIDATE_COUNT,
    BM25_TOP_K,
    VECTOR_TOP_K
)
# 在文件开头（import 之后）添加或确认这些全局变量存在
rag_model = None
cross_encoder = None
neo4j_driver = None
# ============================================================
# 加载环境变量
# ============================================================
load_dotenv()
API_KEY = os.getenv("LLM_API_KEY", os.getenv("DEEPSEEK_API_KEY", ""))  # 请替换
USE_REAL_API = bool(API_KEY and API_KEY != "your-api-key-here")

# ============================================================
# 初始化 DeepSeek 客户端
# ============================================================
client = OpenAI(api_key=API_KEY, base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com")) if API_KEY else None

# ============================================================
# 全局状态
# ============================================================
rag_model = None          # 向量模型
rag_collection = None     # ChromaDB 集合
bm25_index = None         # BM25 对象
bm25_chunks = None        # BM25 对应的文本块列表
cross_encoder = None      # Cross-Encoder 重排序模型
rag_initialized = False
neo4j_driver = None 
# ============================================================
# 生命周期（启动时加载所有模型）
# ============================================================
@asynccontextmanager
async def lifespan(app):
    global rag_collection, bm25_index, bm25_chunks, rag_initialized
    global rag_model, cross_encoder, neo4j_driver

    print("=" * 60)
    print("🚀 AI 知识抽取与智能问答服务启动 (RAG v2.1 - 混合检索 + 图谱)")
    print(f"📌 模型: {'V4-Pro' if USE_V4_PRO else 'deepseek-chat'}")
    print(f"📌 Thinking: {'开启 ✅' if ENABLE_THINKING else '关闭 ❌'}")
    print("=" * 60)

    # ---------- 1. 加载 ChromaDB（向量库） ----------
    try:
        print("🔄 加载 ChromaDB 向量库...")
        chroma_client = chromadb.PersistentClient(path="./chroma_db")
        rag_collection = chroma_client.get_collection("textbook")
        print(f"✅ ChromaDB 加载完成 (共 {rag_collection.count()} 条)")
    except Exception as e:
        print(f"⚠️ ChromaDB 加载失败: {e}")
        rag_collection = None

    # ---------- 2. 加载 BM25（关键词索引） ----------
    try:
        print("🔄 加载 BM25 索引...")
        bm25_path = "./rag_store/bm25_index.pkl"
        if os.path.exists(bm25_path):
            with open(bm25_path, "rb") as f:
                data = pickle.load(f)
                bm25_chunks = data["chunks"]
                bm25_index = data["bm25"]
            print(f"✅ BM25 加载完成 (共 {len(bm25_chunks)} 条)")
        else:
            print("⚠️ BM25 索引未找到，请先运行 python rag_builder.py")
            bm25_index = None
            bm25_chunks = []
    except Exception as e:
        print(f"⚠️ BM25 加载失败: {e}")
        bm25_index = None
        bm25_chunks = []

    # ---------- 3. 加载向量模型（用于在线编码问题） ----------
    try:
        print("🔄 加载 SentenceTransformer 向量模型...")
        from sentence_transformers import SentenceTransformer
        # 使用与 rag_builder.py 相同的模型
        rag_model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
        print("✅ 向量模型加载完成")
    except Exception as e:
        print(f"⚠️ 向量模型加载失败: {e}")
        rag_model = None

    # ---------- 4. 加载 Cross-Encoder 重排序模型（可选） ----------
    try:
        print("🔄 加载 Cross-Encoder 重排序模型...")
        from sentence_transformers import CrossEncoder
        cross_encoder = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')
        print("✅ Cross-Encoder 加载完成")
    except Exception as e:
        print(f"⚠️ Cross-Encoder 加载失败: {e}")
        cross_encoder = None

    # ---------- 5. 连接 Neo4j 知识图谱 ----------
    try:
        print("🔄 连接 Neo4j 知识图谱...")
        neo4j_driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", ""))        # 用户名和密码，请修改为你自己的
        )
        # 测试连接
        with neo4j_driver.session() as session:
            result = session.run("RETURN 1")
            result.single()
        print("✅ Neo4j 连接成功")
    except Exception as e:
        print(f"⚠️ Neo4j 连接失败: {e}")
        neo4j_driver = None

    rag_initialized = True
    yield  # 服务运行期间保持

    # ---------- 清理资源（服务关闭时） ----------
    print("🛑 AI 服务正在关闭...")
    if neo4j_driver:
        neo4j_driver.close()
        print("✅ Neo4j 连接已关闭")
    print("🛑 AI 服务正常关闭")

app = FastAPI(title="AI知识抽取与智能问答 (RAG v2.0)", version="2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

# ============================================================
# Pydantic 模型
# ============================================================
class ExtractRequest(BaseModel):
    text: str
    course_id: str = "default"

class AskRequest(BaseModel):
    question: str

class RecommendRequest(BaseModel):
    learned: list = []

# ============================================================
# 核心 LLM 调用
# ============================================================
def call_llm(prompt: str) -> dict:
    """调用 DeepSeek API"""
    if not USE_REAL_API:
        return {"success": False, "error": "未配置 API Key"}

    try:
        model = "deepseek-v4-pro" if USE_V4_PRO else "deepseek-chat"
        params = {"model": model, "messages": [{"role": "user", "content": prompt}]}

        if ENABLE_THINKING and "v4" in model:
            params["extra_body"] = {"thinking": {"type": "enabled"}}
            params["reasoning_effort"] = REASONING_EFFORT
        else:
            params["temperature"] = TEMPERATURE

        response = client.chat.completions.create(**params)
        return {"success": True, "content": response.choices[0].message.content}
    except Exception as e:
        return {"success": False, "error": f"API 异常: {str(e)}"}

# ============================================================
# 知识抽取（v1.4 Prompt + 文本预处理）
# ============================================================
def extract_knowledge(text: str) -> dict:
    # ---------- 1. 文本预处理 ----------
    preprocessed = preprocess_document(text)
    chapters = preprocessed.get("chapters", [])
    
    # 构建带章节标记的结构化文本
    structured_text = ""
    if chapters and len(chapters) > 1:
        for ch in chapters:
            structured_text += f"【章节】{ch['title']}\n{ch['content']}\n\n"
    else:
        # 如果没有章节分割，直接使用清洗后的全文
        structured_text = preprocessed.get("cleaned_text", text)
    
    # 控制输入长度（避免超出模型上下文，DeepSeek 通常支持 8K-32K，保守取 8000 字符）
    MAX_INPUT_LEN = 8000
    if len(structured_text) > MAX_INPUT_LEN:
        structured_text = structured_text[:MAX_INPUT_LEN] + "\n...（文档过长，已截断至前 8000 字符）"
    
    # ---------- 2. 调用 LLM ----------
    prompt = EXTRACT_PROMPT_TEMPLATE.format(text=structured_text)
    result = call_llm(prompt)
    if not result["success"]:
        return {"error": result["error"]}

    content = result["content"].strip()
    # 清理 Markdown 包裹
    if content.startswith("```json"):
        content = content[7:]
    if content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]

    try:
        data = json.loads(content)
        return data
    except json.JSONDecodeError:
        return {"error": "JSON 解析失败", "raw": content[:300]}

# ============================================================
# 增强 RAG 检索（混合检索 + 重排序）
# ============================================================
def retrieve_contexts(question: str) -> list:
    """仅使用 BM25 关键词检索（临时方案）"""
    global bm25_index, bm25_chunks

    if not rag_initialized or bm25_index is None:
        return []

    try:
        tokenized_q = list(jieba.cut(question))
        scores = bm25_index.get_scores(tokenized_q)
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:RAG_RETRIEVAL_COUNT]
        docs = [bm25_chunks[i] for i in top_indices]
        return docs
    except Exception as e:
        print(f"BM25 检索异常: {e}")
        return []

# ============================================================
# 图谱检索（从 Neo4j 抽取关系上下文）
# ============================================================
def retrieve_from_neo4j(question: str, limit=3) -> list:
    """
    根据问题关键词，从 Neo4j 中提取相关实体及其 1 跳关系
    返回：格式化的文本列表，用于增强 Prompt
    """
    global neo4j_driver
    if neo4j_driver is None:
        return []

    # 1. 简单提取关键词（利用 jieba 分词，取名词和动词，去掉停用词）
    import jieba.posseg as pseg
    # 简单的停用词过滤
    stopwords = {'的', '了', '是', '在', '我', '有', '和', '就', '不', '人', '都', '一', '个', '上', '也', '很', '至', '至', '等'}
    words = [w.word for w in pseg.cut(question) if w.flag.startswith('n') or w.flag.startswith('v')]
    words = [w for w in words if w not in stopwords and len(w) > 1]
    
    # 如果没抽到词，直接用问题本身去匹配（截取前 5 个字）
    if not words:
        words = [question[:2], question[2:4]]

    graph_contexts = []
    with neo4j_driver.session() as session:
        for word in words[:3]:  # 最多取前 3 个关键词，防止查太多
            try:
                # 查询包含该词的实体，并带上它的直接关系（入和出）
                query = """
                MATCH (e:Entity)
                WHERE e.kp_name CONTAINS $word OR e.content CONTAINS $word
                WITH e LIMIT 3
                OPTIONAL MATCH (e)-[r]-(related:Entity)
                RETURN e.kp_name as name, 
                       e.content as content,
                       COLLECT(DISTINCT {rel: type(r), target: related.kp_name}) as relations
                """
                result = session.run(query, word=word)
                for record in result:
                    if record["name"]:
                        rel_text = ""
                        if record["relations"]:
                            # 把关系拼成字符串，例如 "包含 -> 运算器；包含 -> 控制器"
                            rel_parts = [f"{r['rel']} -> {r['target']}" for r in record['relations'] if r['target']]
                            rel_text = "；".join(rel_parts)
                        
                        context_str = f"实体【{record['name']}】"
                        if rel_text:
                            context_str += f"，关系：{rel_text}"
                        if record["content"]:
                            context_str += f"，定义：{record['content'][:50]}..."
                        
                        graph_contexts.append(context_str)
            except Exception as e:
                print(f"图谱检索词 {word} 出错: {e}")
                continue
                
    return graph_contexts
def ask_with_rag(question: str) -> dict:
    # 1. 原有的向量/BM25检索（文本块）
    text_contexts = retrieve_contexts(question)  # 这个就是你原来的检索函数
    
    # 2. 新增：图谱关系检索
    graph_contexts = retrieve_from_neo4j(question)
    
    # 3. 构建最终上下文（文本块 + 图谱关系）
    context_parts = []
    
    if text_contexts:
        # 保留原来的文本块
        for i, doc in enumerate(text_contexts, 1):
            context_parts.append(f"【教材原文 {i}】\n{doc}\n")
    
    if graph_contexts:
        # 插入图谱结构知识，放在文本块前面，让模型优先看到结构
        graph_block = "【知识图谱结构】\n" + "\n".join(graph_contexts)
        context_parts.insert(0, graph_block)  # 把图谱结构放在最前面
    
    if not context_parts:
        # 降级：无检索结果，直接调用 LLM
        prompt = f"请回答以下问题（如果不知道就说不知道）：{question}"
        result = call_llm(prompt)
        if result["success"]:
            return {"answer": result["content"], "references": [], "source_count": 0}
        return {"error": result.get("error", "检索无结果")}

    # 4. 拼接 Prompt
    context_text = "\n---\n".join(context_parts)
    prompt = ASK_PROMPT_TEMPLATE.format(context=context_text, question=question)
    
    result = call_llm(prompt)
    if result["success"]:
        # 引用来源：把文本块和图谱都当做 references 传回去（方便前端展示）
        all_refs = text_contexts + graph_contexts
        return {
            "answer": result["content"],
            "references": all_refs[:6],  # 只取前 6 个
            "source_count": len(all_refs)
        }
    return {"error": result["error"]}

def ask_direct_llm(question: str) -> dict:
    """直接调用 LLM（无 RAG，用于对比测试）"""
    prompt = f"请回答问题：{question}"
    result = call_llm(prompt)
    if result["success"]:
        return {"answer": result["content"]}
    return {"error": result["error"]}

# ============================================================
# API 接口
# ============================================================
@app.get("/")
async def root():
    return {"message": "AI 知识抽取与智能问答 (RAG v2.0)", "status": "running"}

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "rag_ready": rag_collection is not None,
        "bm25_ready": bm25_index is not None,
        "cross_encoder_ready": cross_encoder is not None
    }

@app.post("/extract")
async def extract(req: ExtractRequest):
    if len(req.text) < 50:
        return {"code": 400, "data": {"error": "文本太短，至少 50 个字符"}}
    result = extract_knowledge(req.text)
    if "error" in result:
        return {"code": 500, "data": result}
    return {"code": 200, "data": result}

@app.post("/extract_from_file")
async def extract_from_file(file: UploadFile = File(...)):
    temp_path = f"temp_{file.filename}"
    try:
        with open(temp_path, "wb") as f:
            f.write(await file.read())
        text = extract_text_from_file(temp_path)
        if "失败" in text or "不支持" in text:
            return {"code": 500, "data": {"error": text}}
        if len(text) < 50:
            return {"code": 400, "data": {"error": "文件内容太短"}}
        result = extract_knowledge(text)
        if "error" in result:
            return {"code": 500, "data": result}
        return {"code": 200, "data": result}
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

@app.post("/ask")
async def ask(req: AskRequest):
    """RAG 增强问答"""
    print(f"❓ [RAG] 问题: {req.question[:50]}...")
    if len(req.question) < 2:
        return {"code": 400, "answer": "问题太短"}
    result = ask_with_rag(req.question)
    if "error" in result:
        return {"code": 500, "answer": f"抱歉：{result['error']}", "references": [], "source_count": 0}
    return {"code": 200, **result}

@app.post("/ask_direct")
async def ask_direct(req: AskRequest):
    """直接调用 LLM（无 RAG，用于对比测试）"""
    print(f"❓ [Direct] 问题: {req.question[:50]}...")
    if len(req.question) < 2:
        return {"code": 400, "answer": "问题太短"}
    result = ask_direct_llm(req.question)
    if "error" in result:
        return {"code": 500, "answer": f"抱歉：{result['error']}"}
    return {"code": 200, "answer": result["answer"]}

@app.post("/recommend")
async def recommend(req: RecommendRequest):
    # 模拟推荐（后续可接 Neo4j）
    mock = ["逻辑回归", "梯度下降", "神经网络", "反向传播", "CNN"]
    result = [r for r in mock if r not in req.learned]
    return {"code": 200, "recommend": result[:5]}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)