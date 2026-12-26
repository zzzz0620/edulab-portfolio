# extract_pipeline.py
"""
知识图谱抽取流水线：长文档切分 → 分批抽取 → 合并消重 → 批量生成Cypher
集成优化点：①长文档滑动窗口切分 ②同名实体语义合并 ③批量Neo4j写入
"""
import json
import hashlib
import re
from typing import List, Dict, Any, Set
from difflib import SequenceMatcher
from collections import defaultdict
import os
import sys
sys.path.insert(0, '.')  # 确保当前目录在路径
from knowledge.llm_client import llm_client
from preprocess import preprocess_document   # preprocess.py 在根目录，可直接 import

# ============================================================
# 1. 长文档切分策略（按章节 + 滑动窗口）
# ============================================================

def split_document_by_chapters(text: str, max_chunk_size: int = 4000, overlap: int = 200) -> List[Dict]:
    """
    按章节 + 滑动窗口切分长文档
    返回: [{"chunk_id": 0, "title": "第1章", "content": "...", "chapter": "第1章"}, ...]
    """
    # 先按章节分割（复用 preprocess 模块）
    try:
        from .preprocess import split_chapters
        chapters = split_chapters(text)
    except ImportError:
        # 兜底：简单按"第X章"分割
        chapters = _simple_chapter_split(text)
    
    chunks = []
    chunk_id = 0
    
    for ch in chapters:
        title = ch.get("title", "未命名章节")
        content = ch.get("content", "")
        
        if not content.strip():
            continue
            
        # 如果章节内容不长，直接作为一个块
        if len(content) <= max_chunk_size:
            chunks.append({
                "chunk_id": chunk_id,
                "title": title,
                "content": content,
                "chapter": title
            })
            chunk_id += 1
        else:
            # 大章节：按段落滑动窗口切分
            paragraphs = content.split('\n\n')
            current_chunk = ""
            
            for para in paragraphs:
                if not para.strip():
                    continue
                
                if len(current_chunk) + len(para) > max_chunk_size and current_chunk:
                    chunks.append({
                        "chunk_id": chunk_id,
                        "title": title,
                        "content": current_chunk,
                        "chapter": title
                    })
                    chunk_id += 1
                    
                    # 保留重叠部分
                    overlap_text = current_chunk[-overlap:] if len(current_chunk) > overlap else current_chunk
                    current_chunk = overlap_text + para
                else:
                    if current_chunk:
                        current_chunk += "\n\n" + para
                    else:
                        current_chunk = para
            
            if current_chunk:
                chunks.append({
                    "chunk_id": chunk_id,
                    "title": title,
                    "content": current_chunk,
                    "chapter": title
                })
                chunk_id += 1
    
    print(f"📊 文档切分完成：共 {len(chunks)} 个块")
    return chunks


def _simple_chapter_split(text: str) -> List[Dict]:
    import re
    chapters = []
    pattern = re.compile(r'^(第[一二三四五六七八九十百千万0-9]+章\s*.*?)$', re.MULTILINE)
    parts = pattern.split(text)   # 这里改为调用 split 方法
    current_title = "前言"
    current_content = []
    for part in parts:
        if not part.strip():
            continue
        if re.match(r'^第[一二三四五六七八九十百千万0-9]+章', part.strip()):
            if current_content:
                chapters.append({"title": current_title, "content": '\n'.join(current_content)})
            current_title = part.strip()
            current_content = []
        else:
            current_content.append(part)
    if current_content:
        chapters.append({"title": current_title, "content": '\n'.join(current_content)})
    return chapters if chapters else [{"title": "全文", "content": text}]


# ============================================================
# 2. 单块抽取函数（直接使用已转义的模板）
# ============================================================

def extract_single_chunk(text: str, chapter: str, course_id: str = "temp") -> Dict:
    """
    使用 llm_client + AI组原版 Prompt 抽取（带诊断日志）
    """
    try:
        from knowledge.llm_client import llm_client
        from config.prompts import EXTRACT_PROMPT_TEMPLATE
        
        # ====== 诊断 1：检查 LLM 是否配置 ======
        print(f"  🔍 llm_client.is_configured = {llm_client.is_configured}")
        if not llm_client.is_configured:
            print("  ⚠️ LLM 未配置，跳过该块")
            return {"knowledge_points": [], "relations": []}
        
        # 截断文本
        if len(text) > 8000:
            text = text[:8000] + "\n...（截断）"
        
        # ====== 诊断 2：打印 Prompt 长度 ======
        prompt = EXTRACT_PROMPT_TEMPLATE.replace("{text}", text)
        print(f"  🔍 Prompt 长度: {len(prompt)} 字符")
        
        # ====== 诊断 3：调用 LLM ======
        print(f"  🔍 正在调用 LLM API...")
        result = llm_client.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=4000,
            timeout=45
        )
        
        # ====== 诊断 4：检查 API 返回 ======
        if "error" in result:
            print(f"  ⚠️ API 返回错误: {result['error']}")
            return {"knowledge_points": [], "relations": []}
        
        print(f"  🔍 API 返回内容长度: {len(result.get('content', ''))} 字符")
        
        content = result["content"].strip()
        # 清理 Markdown 包裹
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        
        # ====== 诊断 5：尝试解析 JSON ======
        try:
            data = json.loads(content)
            kp_count = len(data.get("knowledge_points", []))
            rel_count = len(data.get("relations", []))
            print(f"  ✅ 解析成功: {kp_count} 个知识点, {rel_count} 条关系")
            return data
        except json.JSONDecodeError as e:
            print(f"  ⚠️ JSON 解析失败: {e}")
            print(f"  📄 原始返回片段: {content[:300]}...")
            return {"knowledge_points": [], "relations": []}
            
    except Exception as e:
        print(f"  ❌ 抽取异常: {e}")
        import traceback
        traceback.print_exc()
        return {"knowledge_points": [], "relations": []}


# ============================================================
# 3. 分批抽取 + 结果合并
# ============================================================

def batch_extract_knowledge(text: str, course_id: str = "temp", max_chunk_size: int = 4000) -> Dict:
    """
    分批抽取知识点，自动合并结果
    优化：对于短文档直接单块抽取，避免不必要的切分
    """
    print("=" * 60)
    print("🚀 开始分批抽取（使用本地 LLM + 转义 Prompt）")
    print(f"📖 文档长度: {len(text)} 字符")
    print(f"📏 分块大小: {max_chunk_size}")
    print("=" * 60)
    
    # ✅ 优化：如果文档长度小于 max_chunk_size*2，直接作为一个块
    if len(text) <= max_chunk_size * 2:
        print("📌 文档较短，采用单块抽取模式...")
        chunks = [{
            "chunk_id": 0,
            "title": "全文",
            "content": text,
            "chapter": "全文"
        }]
    else:
        # 正常切分
        chunks = split_document_by_chapters(text, max_chunk_size)
    
    print(f"📊 切分为 {len(chunks)} 个块")
    
    all_kps = []
    all_relations = []
    
    # 逐块抽取（去重：避免同一块被多次处理）
    processed_titles = set()
    for i, chunk in enumerate(chunks):
        # 用标题+内容前50字符作为唯一标识，防止重复
        chunk_key = chunk['title'] + chunk['content'][:50]
        if chunk_key in processed_titles:
            print(f"  ⚠️ 跳过重复块: {chunk['title']}")
            continue
        processed_titles.add(chunk_key)
        
        print(f"  🔄 正在抽取第 {i+1}/{len(chunks)} 块... ({chunk['title']})")
        
        result = extract_single_chunk(chunk["content"], chunk["chapter"], course_id)
        
        if result and result.get("knowledge_points"):
            kps = result.get("knowledge_points", [])
            rels = result.get("relations", [])
            for kp in kps:
                kp["source_chapter"] = chunk["chapter"]
                kp["source_chunk"] = chunk["chunk_id"]
            all_kps.extend(kps)
            all_relations.extend(rels)
            print(f"     ✓ 抽取到 {len(kps)} 个知识点，{len(rels)} 条关系")
        else:
            print(f"     ⚠️ 该块未抽取到有效知识点")
    
    print(f"\n📊 原始抽取总计：{len(all_kps)} 个实体，{len(all_relations)} 条关系")

    # 始终做同名/同内容去重（原先 >=30 就跳过，导致冗余实体漏合并）
    merged = dedup_exact(all_kps, all_relations)
    removed = len(all_kps) - len(merged["knowledge_points"])
    print(f"🧹 去重：移除 {removed} 个冗余实体，保留 {len(merged['knowledge_points'])} 个实体、{len(merged['relations'])} 条关系")

    return merged


# ============================================================
# 4. 后处理消重模块（核心）
# ============================================================

def merge_knowledge(kps: List[Dict], relations: List[Dict], similarity_threshold: float = 0.85) -> Dict:
    """
    合并重复的知识点实体和关系
    """
    if not kps:
        return {"knowledge_points": [], "relations": []}
    
    # 4.1 标准化 kp_id
    for kp in kps:
        if "kp_id" not in kp or not kp["kp_id"]:
            name = kp.get("name", "")
            kp["kp_id"] = f"kp_{hashlib.md5(name.encode()).hexdigest()[:8]}"
    
    # 4.2 按名称精确分组
    name_to_kps = defaultdict(list)
    for kp in kps:
        name = kp.get("name", "").strip()
        if name:
            name_to_kps[name].append(kp)
    
    # 4.3 相似度匹配合并
    merged_names = set()
    name_mapping = {}
    name_list = list(name_to_kps.keys())
    
    for i, name1 in enumerate(name_list):
        if name1 in merged_names:
            continue
        merged_names.add(name1)
        
        for j in range(i + 1, len(name_list)):
            name2 = name_list[j]
            if name2 in merged_names:
                continue
            
            sim = SequenceMatcher(None, name1, name2).ratio()
            if sim >= similarity_threshold or name1 in name2 or name2 in name1:
                if len(name2) > len(name1):
                    name_mapping[name2] = name1
                else:
                    name_mapping[name1] = name2
                merged_names.add(name2)
                name_to_kps[name1].extend(name_to_kps[name2])
                del name_to_kps[name2]
    
    # 4.4 合并每个名称组为一个实体
    merged_kps = []
    old_to_new_id = {}
    
    for name, kp_list in name_to_kps.items():
        main_kp = max(kp_list, key=lambda x: len(x.get("content", "")))
        
        # 收集所有属性
        merged_attrs = {}
        for kp in kp_list:
            attrs = kp.get("attributes", {})
            if isinstance(attrs, dict):
                for key, val in attrs.items():
                    if val and not merged_attrs.get(key):
                        merged_attrs[key] = val
        
        # 收集所有类型
        types = [kp.get("type", "concept") for kp in kp_list if kp.get("type")]
        main_type = max(set(types), key=types.count) if types else "concept"
        
        # 收集章节来源
        chapters = list(set([kp.get("source_chapter", "") for kp in kp_list if kp.get("source_chapter")]))
        
        new_id = f"kp_{hashlib.md5(name.encode()).hexdigest()[:8]}"
        for kp in kp_list:
            old_to_new_id[kp.get("kp_id")] = new_id
        
        merged_kp = {
            "kp_id": new_id,
            "name": name,
            "type": main_type,
            "category": main_kp.get("category", ""),
            "chapter": chapters[0] if chapters else "",
            "difficulty": main_kp.get("difficulty", 2),
            "content": main_kp.get("content", ""),
            "attributes": merged_attrs,
            "source_chapters": chapters
        }
        merged_kps.append(merged_kp)
    
    # 4.5 合并关系（更新 kp_id）
    merged_relations = []
    relation_set = set()
    
    for rel in relations:
        from_id = old_to_new_id.get(rel.get("from", ""), rel.get("from", ""))
        to_id = old_to_new_id.get(rel.get("to", ""), rel.get("to", ""))
        rel_type = rel.get("type", "RELATED_TO")
        
        if from_id and to_id and from_id != to_id:
            key = f"{from_id}|{to_id}|{rel_type}"
            if key not in relation_set:
                relation_set.add(key)
                merged_relations.append({
                    "from": from_id,
                    "to": to_id,
                    "type": rel_type
                })
    
    return {
        "knowledge_points": merged_kps,
        "relations": merged_relations
    }


def dedup_exact(kps: List[Dict], relations: List[Dict]) -> Dict:
    """
    同名 / 同内容去重（精确匹配，不做模糊相似度）：
      - 完全同名：保留 content 最全的一条；
      - 完全同 content（忽略空白）：保留 name 最短的一条；
    并重映射关系（from/to 指向被合并实体的 id），丢弃悬空 / 自环 / 重复关系。
    """
    if not kps:
        return {"knowledge_points": [], "relations": []}

    # 0) 补齐 kp_id
    for kp in kps:
        if not kp.get("kp_id"):
            kp["kp_id"] = f"kp_{hashlib.md5((kp.get('name', '') or '').encode()).hexdigest()[:8]}"

    def _norm(s: str) -> str:
        return re.sub(r"\s+", "", s or "")

    old_to_new: Dict[str, str] = {}
    final: List[Dict] = []
    seen_name: Dict[str, int] = {}
    seen_content: Dict[str, int] = {}

    for kp in kps:
        old_id = kp["kp_id"]
        name = (kp.get("name") or "").strip()
        content_norm = _norm(kp.get("content"))

        # 同名 → 合并，保留 content 更全者
        if name and name in seen_name:
            j = seen_name[name]
            if len(kp.get("content", "")) > len(final[j].get("content", "")):
                final[j]["content"] = kp.get("content", "")
            old_to_new[old_id] = final[j]["kp_id"]
            continue

        # 同 content → 合并，保留 name 更短者
        if content_norm and content_norm in seen_content:
            j = seen_content[content_norm]
            exist_name = final[j].get("name", "")
            if name and (not exist_name or len(name) < len(exist_name)):
                final[j]["name"] = name
            old_to_new[old_id] = final[j]["kp_id"]
            continue

        # 新实体
        new_id = f"kp_{hashlib.md5(name.encode()).hexdigest()[:8]}"
        old_to_new[old_id] = new_id
        kp["kp_id"] = new_id
        final.append(kp)
        if name:
            seen_name[name] = len(final) - 1
        if content_norm:
            seen_content[content_norm] = len(final) - 1

    # 重映射关系
    merged_relations: List[Dict] = []
    relation_set: Set = set()
    for rel in (relations or []):
        f = old_to_new.get(rel.get("from", ""), rel.get("from", ""))
        t = old_to_new.get(rel.get("to", ""), rel.get("to", ""))
        rt = (rel.get("type", "RELATED_TO") or "RELATED_TO").upper()
        if f and t and f != t:
            key = f"{f}|{t}|{rt}"
            if key not in relation_set:
                relation_set.add(key)
                merged_relations.append({"from": f, "to": t, "type": rt})

    return {"knowledge_points": final, "relations": merged_relations}


# ============================================================
# 5. 生成 Neo4j 批量 Cypher（增强版，包含完整错误处理）
# ============================================================

def generate_neo4j_cypher(knowledge_points: List[Dict], relations: List[Dict], course_id: str) -> Dict:
    """生成批量创建节点和关系的 Cypher 语句"""
    if not knowledge_points:
        return {
            "nodes_cypher": "",
            "course_cypher": "",
            "relations_cypher": "",
            "params": {}
        }
    
    # 确保每个知识点都有 kp_id
    for i, kp in enumerate(knowledge_points):
        if not kp.get("kp_id"):
            name = kp.get("name", f"kp_{i}")
            kp["kp_id"] = f"kp_{hashlib.md5(name.encode()).hexdigest()[:8]}"
    
    # 构建节点列表（将 attributes 转为 JSON 字符串）
    nodes = []
    for kp in knowledge_points:
        # 处理 attributes：将字典转为 JSON 字符串，避免 Neo4j 类型错误
        attrs = kp.get("attributes", {})
        if isinstance(attrs, dict):
            attrs_json = json.dumps(attrs, ensure_ascii=False) if attrs else "{}"
        else:
            attrs_json = str(attrs) if attrs else "{}"
        
        nodes.append({
            "kp_id": kp.get("kp_id", ""),
            "name": kp.get("name", ""),
            "type": kp.get("type", "concept"),
            "category": kp.get("category", ""),
            "chapter": kp.get("chapter", ""),
            "difficulty": int(kp.get("difficulty", 2)),
            "content": kp.get("content", ""),
            "attributes": attrs_json  # 存储为 JSON 字符串
        })
    
    # 构建关系列表（过滤无效关系）
    valid_relations = []
    for rel in (relations or []):
        from_id = rel.get("from", "")
        to_id = rel.get("to", "")
        rel_type = rel.get("type", "RELATED_TO")
        if from_id and to_id and from_id != to_id:
            valid_relations.append({
                "from": from_id,
                "to": to_id,
                "type": rel_type.upper()
            })
    
    params = {
        "nodes": nodes,
        "kp_ids": [kp["kp_id"] for kp in knowledge_points],
        "relations": valid_relations,
        "course_id": course_id
    }
    
    return {
        "nodes_cypher": """
UNWIND $nodes AS node
MERGE (kp:KnowledgePoint {kp_id: node.kp_id})
SET kp.kp_name = node.name,
    kp.kp_type = node.type,
    kp.category = node.category,
    kp.chapter = node.chapter,
    kp.difficulty = node.difficulty,
    kp.content = node.content,
    kp.attributes = node.attributes
RETURN count(kp) as created
""",
        "course_cypher": """
MATCH (c:Course {course_id: $course_id})
UNWIND $kp_ids AS kp_id
MATCH (kp:KnowledgePoint {kp_id: kp_id})
MERGE (c)-[:CONTAINS]->(kp)
RETURN count(kp) as linked
""",
        "relations_cypher": """
UNWIND $relations AS rel
MATCH (a:KnowledgePoint {kp_id: rel.from})
MATCH (b:KnowledgePoint {kp_id: rel.to})
MERGE (a)-[r:RELATION {type: rel.type}]->(b)
RETURN count(r) as created
""",
        "params": params
    }


# ============================================================
# 6. 完整流水线入口
# ============================================================

def run_extract_pipeline(text: str, course_id: str, max_chunk_size: int = 4000) -> Dict:
    """
    完整抽取流水线：切分 → 分批抽取 → 合并消重 → 生成 Cypher
    """
    print("=" * 60)
    print("🚀 开始知识图谱抽取流水线")
    print("=" * 60)
    
    # Step 1: 分批抽取 + 合并
    result = batch_extract_knowledge(text, course_id, max_chunk_size)
    
    if not result.get("knowledge_points"):
        return {"error": "未抽取到任何知识点"}
    
    # Step 2: 生成 Neo4j Cypher
    try:
        cypher_data = generate_neo4j_cypher(
            result["knowledge_points"],
            result.get("relations", []),
            course_id
        )
        print(f"📊 生成 Cypher: {len(cypher_data['params'].get('nodes', []))} 个节点，{len(cypher_data['params'].get('relations', []))} 条关系")
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"error": f"生成 Cypher 失败: {str(e)}"}
    
    return {
        "knowledge_points": result["knowledge_points"],
        "relations": result.get("relations", []),
        "cypher": cypher_data,
        "total_kps": len(result["knowledge_points"]),
        "total_relations": len(result.get("relations", []))
    }


# ============================================================
# 7. 测试入口（可选）
# ============================================================
if __name__ == "__main__":
    # 快速测试
    test_text = """
    计算机系统不同于一般的电子设备,它是一个由硬件、软件组成的复杂的自动化设备。
    计算机从总体上来说分为两大类:一类是电子模拟计算机,另一类是电子数字计算机。
    电子数字计算机进一步又可分为专用计算机和通用计算机。
    通用计算机可分为超级计算机、大型机、服务器、PC机、单片机和多核机六类。
    """
    result = run_extract_pipeline(test_text, "course_test", max_chunk_size=2000)
    print(f"\n✅ 最终抽取: {result['total_kps']} 个知识点")

# ============================================================
# 单次抽取（快速模式，适用于上下文足够大的模型）
# ============================================================
def extract_single_pass(text: str, course_id: str = "temp") -> Dict:
    """单次 LLM 抽取，不切分文档，适用于上下文窗口大的模型（如 DeepSeek）"""
    from .knowledge.llm_client import llm_client
    from .config.prompts import EXTRACT_PROMPT_TEMPLATE

    if not llm_client.is_configured:
        return {"error": "LLM 未配置"}

    # 控制输入长度，确保不超出模型上下文（DeepSeek 支持 32K，保守取 8000 字符）
    MAX_INPUT = 8000
    if len(text) > MAX_INPUT:
        # 保留前 MAX_INPUT 个字符（通常包含前言和前几章，已足够）
        text = text[:MAX_INPUT] + "\n...（文档过长，已截断至前 8000 字符）"

    prompt = EXTRACT_PROMPT_TEMPLATE.format(text=text)
    result = llm_client.chat(
        [{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=4000,
        timeout=60
    )
    if "error" in result:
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
        return {"error": "JSON 解析失败", "raw": content[:200]}