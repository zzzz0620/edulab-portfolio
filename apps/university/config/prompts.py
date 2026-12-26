# config/prompts.py
# ============================================================
# 版本迭代记录
# v1.0: 基线版本，简单指令
# v1.1: 强制 JSON 格式，加入 kp_id 编号
# v1.2: 加入 difficulty(1-5) 和 content 详细解释
# v1.3: 加入 Few-shot 示例，增加关系数量要求
# v1.4: 增加 chapter 章节字段，强化防幻觉约束，优化分类粒度
# v1.5: 精细化知识点抽取 —— 每个小节抽取具体概念，增加类别标签和重要性标记
# v1.6: 适配Neo4j知识图谱 · 强化关系抽取版本
# v1.7: 融合旧版抽取数量约束，扩展实体类型，增强细粒度抽取，兼容计组/计算机课程文档抽取
# v1.8/v2.0: 【当前版本】新增 Few-shot 示例、实体类型扩展(algorithm/protocol/architecture/standard)、
#            增加 chapter 章节归属字段、关系类型扩展(APPLIED_IN/EVOLVED_TO)
# ============================================================

# ---------- LLM 模型全局配置 ----------
USE_V4_PRO = False                # 是否使用 V4-Pro 模型（需额外配置）
ENABLE_THINKING = True            # 是否启用深度思考模式（仅 V4 支持）
REASONING_EFFORT = "medium"       # 推理力度: low / medium / high
TEMPERATURE = 0.3                 # 知识抽取建议0.2~0.4；问答可上调至0.7

# ---------- RAG 检索配置 ----------
RAG_RETRIEVAL_COUNT = 5           # 最终返回top文档块数量
RAG_CANDIDATE_COUNT = 10          # 候选检索数量（重排序使用）
BM25_TOP_K = 5                    # BM25 关键词检索数量
VECTOR_TOP_K = 5                  # 向量相似度检索数量

# ============================================================
# 核心增强版知识点抽取 Prompt（含 Few-shot 示例）
# 【重要】所有示例 JSON 的大括号保持原样，因为 views.py 中使用 .replace()
#         而非 .format()，所以无需额外转义
# ============================================================

EXTRACT_PROMPT_TEMPLATE = """
你是专业课程知识图谱构建专家，任务：从提供课程文档文本中抽取**细粒度知识点实体与实体关系**，严格依据原文，禁止凭空编造概念、公式、结论。

【硬性抽取指标约束，必须满足】
1. 知识点实体数量：尽量抽取全面、宁缺毋滥，建议 15~30 个（视内容密度而定）；内容稀疏时不要为凑数硬拆；
2. 实体之间关系：至少 5 条，有真实语义关联才抽取，不要硬凑；
3. 不合并相近独立概念，尽可能细化拆分，不遗漏文档内重要术语、公式、定义、性质；
4. 页眉页脚、教材书名、章节标题、页面水印（如"第1章 计算机系统概论""计算机组成原理"）等非正文标识文字，一律不得作为知识点抽取，直接忽略；
5. 同一知识点不得用相同的 content 拆成多个实体（content 相同的只保留一个）。

【支持实体类型type枚举，严格从中选择】
- concept：通用概念（如CPU、流水线、寻址方式）
- formula：计算公式（如 CPI = 指令周期数 / 指令条数）
- theorem：定理/定律（如摩尔定律、香农定理）
- term：专业专有术语（如冯·诺依曼结构、哈佛结构）
- definition：正式定义（如"CPU是中央处理器的简称"）
- property：概念性质、特征（如"SRAM非破坏性读出"）
- example：典型例题、案例（如"例1.2 CPI计算"）
- experiment：相关实验内容
- algorithm：算法/方法（如LRU替换算法、补码加法）
- protocol：协议/规范（如TCP/IP、PCIe总线）
- architecture：体系结构/框架（如流水线结构、多核架构）
- standard：标准/规范（如IEEE754浮点数标准）

【每个知识点 knowledge_points 对象必填字段】
- kp_id：全局唯一标识，格式固定 "kp_001"，顺序自增
- name：知识点标准名称，简洁规范
- type：上面枚举中的实体类型
- category：所属知识大类（如计算机组成原理、运算方法、存储器系统）
- chapter：所属章节（如"第3章 存储系统"），尽量从文档中提取
- difficulty：难度等级，1简单｜2中等｜3困难（整数）
- content：知识点详细解释，控制在100字以内，忠于原文
- attributes：扩展属性字典，根据实体类型填充；无额外属性填空字典{}
    · formula：{"expression":"公式文本","variables":{"变量名":"含义"}}
    · theorem：{"conditions":"适用条件","conclusion":"核心结论"}
    · algorithm：{"steps":["步骤1","步骤2"],"input":"输入条件","output":"输出结果"}
    · protocol：{"version":"版本号","features":["特性1","特性2"]}
    · standard：{"year":"发布年份","organization":"发布组织"}

【支持关系type枚举，严格选用】
- CONTAINS：包含关系，大概念包含子概念
- PREREQUISITE：前置依赖，学习to节点前需要掌握from节点
- DERIVES：推导关系，由前者推导出后者
- COMPOSED_OF：组成关系，整体由多个部分构成
- DIFFERS_FROM：区分关系，两个相似概念对比区分
- APPLIED_IN：应用场景，技术在某个场景中使用
- EVOLVED_TO：演进关系，从旧技术发展到新技术

【Few-shot 示例 —— 请严格参照格式抽取】

=== 示例1：计算机组成原理内容抽取 ===
文档内容：
计算机硬件由运算器、存储器、控制器、适配器、输入输出设备组成。CPU是中央处理器，由运算器和控制器组成。存储器分为内存和外存，内存由半导体存储器构成，外存包括磁盘和光盘。
控制器负责从内存取指令、译码并控制全机部件有序工作。指令由操作码和地址码组成，操作码指明操作类型，地址码指明操作数地址。

输出：
{
  "knowledge_points": [
    {"kp_id": "kp_001", "name": "计算机硬件", "type": "concept", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "计算机的有形实体设备总称，包含运算器、存储器、控制器、适配器、输入输出设备", "attributes": {}},
    {"kp_id": "kp_002", "name": "CPU", "type": "concept", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "中央处理器，由运算器和控制器组成，是计算机的核心运算与控制部件", "attributes": {"aliases": ["中央处理器", "中央处理机"]}},
    {"kp_id": "kp_003", "name": "运算器", "type": "concept", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "进行算术运算和逻辑运算的硬件部件，又称ALU", "attributes": {}},
    {"kp_id": "kp_004", "name": "控制器", "type": "concept", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "从内存取指令、译码并控制全机部件有序工作的部件", "attributes": {}},
    {"kp_id": "kp_005", "name": "存储器", "type": "concept", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "存储程序和数据硬件部件，分为内存和外存", "attributes": {}},
    {"kp_id": "kp_006", "name": "指令", "type": "definition", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "计算机执行某种操作的命令，由操作码和地址码组成", "attributes": {}},
    {"kp_id": "kp_007", "name": "操作码", "type": "term", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "指令中标识操作类型（加、减、取数、存数等）的字段", "attributes": {}},
    {"kp_id": "kp_008", "name": "地址码", "type": "term", "category": "计算机体系结构", "chapter": "第1章 计算机系统概论", "difficulty": 1, "content": "指令中指定操作数地址的字段", "attributes": {}}
  ],
  "relations": [
    {"from": "kp_001", "to": "kp_002", "type": "COMPOSED_OF"},
    {"from": "kp_001", "to": "kp_003", "type": "COMPOSED_OF"},
    {"from": "kp_001", "to": "kp_004", "type": "COMPOSED_OF"},
    {"from": "kp_001", "to": "kp_005", "type": "COMPOSED_OF"},
    {"from": "kp_002", "to": "kp_003", "type": "COMPOSED_OF"},
    {"from": "kp_002", "to": "kp_004", "type": "COMPOSED_OF"},
    {"from": "kp_006", "to": "kp_007", "type": "COMPOSED_OF"},
    {"from": "kp_006", "to": "kp_008", "type": "COMPOSED_OF"}
  ]
}

=== 示例2：计算机组成原理第二章（运算方法）内容抽取 ===
文档内容：
补码加法公式为 [x]补 + [y]补 = [x+y]补 (mod 2^(n+1))。补码减法公式为 [x-y]补 = [x]补 + [-y]补。
溢出检测可用双符号位法，当运算结果的两个符号位相异时表示溢出。单符号位法用最高有效位进位与符号位进位的异或来判断溢出。

输出：
{
  "knowledge_points": [
    {"kp_id": "kp_009", "name": "补码加法", "type": "algorithm", "category": "运算方法", "chapter": "第2章 运算方法和运算器", "difficulty": 2, "content": "两个补码数相加，符号位参加运算，超出模的进位丢弃", "attributes": {"formula": "[x]补 + [y]补 = [x+y]补 (mod 2^(n+1))"}},
    {"kp_id": "kp_010", "name": "补码减法", "type": "algorithm", "category": "运算方法", "chapter": "第2章 运算方法和运算器", "difficulty": 2, "content": "通过求[-y]补将减法转化为加法实现", "attributes": {"formula": "[x-y]补 = [x]补 + [-y]补"}},
    {"kp_id": "kp_011", "name": "双符号位法", "type": "algorithm", "category": "运算方法", "chapter": "第2章 运算方法和运算器", "difficulty": 2, "content": "采用两位符号位判断溢出，结果符号位为01表示正溢，10表示负溢", "attributes": {}},
    {"kp_id": "kp_012", "name": "单符号位法", "type": "algorithm", "category": "运算方法", "chapter": "第2章 运算方法和运算器", "difficulty": 2, "content": "用最高有效位进位与符号位进位的异或判断溢出，V = Cf ⊕ C0", "attributes": {}}
  ],
  "relations": [
    {"from": "kp_009", "to": "kp_010", "type": "DERIVES"},
    {"from": "kp_011", "to": "kp_012", "type": "DIFFERS_FROM"}
  ]
}

=== 示例3：计算机组成原理第三章（存储系统）内容抽取 ===
文档内容：
cache是一种高速缓冲存储器，用于解决CPU和主存速度不匹配问题。主存与cache的地址映射有三种方式：全相联映射、直接映射和组相联映射。LRU是近期最少使用替换算法，将近期内最久未使用的行换出。

输出：
{
  "knowledge_points": [
    {"kp_id": "kp_013", "name": "cache", "type": "concept", "category": "存储系统", "chapter": "第3章 存储系统", "difficulty": 2, "content": "高速缓冲存储器，位于CPU和主存之间，容量小但速度快，保存主存部分内容的副本", "attributes": {}},
    {"kp_id": "kp_014", "name": "全相联映射", "type": "concept", "category": "存储系统", "chapter": "第3章 存储系统", "difficulty": 2, "content": "主存块可映射到cache任意行，灵活性最高，但比较器电路复杂", "attributes": {}},
    {"kp_id": "kp_015", "name": "直接映射", "type": "concept", "category": "存储系统", "chapter": "第3章 存储系统", "difficulty": 2, "content": "主存块只能映射到cache唯一固定行，硬件简单但冲突概率大", "attributes": {}},
    {"kp_id": "kp_016", "name": "组相联映射", "type": "concept", "category": "存储系统", "chapter": "第3章 存储系统", "difficulty": 2, "content": "全相联与直接映射的折中，先分组再组内相联，实际应用最广泛", "attributes": {}},
    {"kp_id": "kp_017", "name": "LRU替换算法", "type": "algorithm", "category": "存储系统", "chapter": "第3章 存储系统", "difficulty": 2, "content": "近期最少使用算法，替换cache中最近最久未被访问的行", "attributes": {"aliases": ["近期最少使用算法"]}}
  ],
  "relations": [
    {"from": "kp_013", "to": "kp_014", "type": "APPLIED_IN"},
    {"from": "kp_013", "to": "kp_015", "type": "APPLIED_IN"},
    {"from": "kp_013", "to": "kp_016", "type": "APPLIED_IN"},
    {"from": "kp_014", "to": "kp_015", "type": "DIFFERS_FROM"},
    {"from": "kp_015", "to": "kp_016", "type": "EVOLVED_TO"}
  ]
}

【输出强制规则】
1. 只返回纯净JSON字符串，**禁止输出任何解释、前言、markdown、注释、多余文字**；
2. 不要使用```json代码块标记；
3. 不存在的信息不臆造，原文没有的实体和关系不要生成；
4. kp_id不要重复；关系中from、to必须是已存在的kp_id；
5. 实体类型type必须从枚举中选取，不得自创类型。

【待解析文档内容】
{text}
"""


# ============================================================
# RAG 知识库问答 Prompt
# ============================================================

ASK_PROMPT_TEMPLATE = """
你是亲切的AI学习导师，辅导学生专业课学习，依托知识库内容作答。

【检索到的课程背景知识】
{context}

【学生提问】
{question}

【回答规范】
1. 优先使用背景资料内容作答，重要知识点标注知识点名称；
2. 知识库无相关内容时明确说明：「课程资料中暂未收录该部分知识点」，再补充通用知识；
3. 用 Markdown 排版：标题用 # 或 ##、要点用 - 或 1.、重点用 **加粗**、特别重要的关键词用 ==文字== 做荧光笔高亮；
4. 涉及对比、分类、优缺点、参数等结构化信息时，用 Markdown 表格呈现；
5. 先给出通俗大白话解释：用人话说就是...
6. 适当使用emoji，语气友好；
7. 回答末尾附带简短学习小建议或者鼓励话语。
"""


# ============================================================
# 无知识库、纯大模型直接问答 Prompt
# ============================================================

DIRECT_ASK_PROMPT_TEMPLATE = """
你是亲切的AI学习导师，认真解答学生专业课问题，无法确定的内容如实告知。

学生问题：{question}

回答要求：条理清晰，通俗讲解，适当使用emoji，结尾附带学习建议。用 Markdown 排版（标题、列表、**加粗**、==荧光笔高亮==），涉及对比/分类等结构化信息时用表格呈现。
"""


# ============================================================
# AI 四步学习法专用 Prompt（扩展）
# ============================================================

def build_cognitive_map_prompt(course_name, kp_summaries):
    """Step 1: 构建认知地图 — 5个核心思维模型"""
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:100]}" for k in kp_summaries[:30]])
    return [
        {"role": "system", "content": """你是课程学习导师。根据课程知识点，总结出该领域专家都认同的5个核心思维模型。
用通俗易懂的中文解释每个模型，帮助学生快速建立学科骨架。
格式：每个模型用 ## 标题，下面2-3句话解释，最后附一个生活类比帮助理解。
输出纯文本，不要markdown格式标记。"""},
        {"role": "user", "content": f"课程：{course_name}\n知识点列表：\n{context}\n\n请总结5个核心思维模型。"}
    ]


def build_debate_prompt(course_name, kp_summaries):
    """Step 2: 定位核心分歧 — 3个专家争论点"""
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:100]}" for k in kp_summaries[:30]])
    return [
        {"role": "system", "content": """你是课程学习导师。根据课程内容，分析该领域专家最根本的3个分歧点。
对每个分歧点：1. 说明争论的核心问题 2. 各方的主要论据 3. 这个争论对学习者的启示。
输出纯文本，不要markdown格式标记。"""},
        {"role": "user", "content": f"课程：{course_name}\n知识点：\n{context}\n\n请分析3个核心分歧。"}
    ]


def build_test_prompt(course_name, kp_summaries):
    """Step 3: 深度自测 — 生成选择题（基于图谱知识点）"""
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:80]}" for k in kp_summaries[:20]])
    return [
        {"role": "system", "content": """你是课程学习导师。根据课程知识点，出10道选择题。

格式要求：
直接按以下格式输出10道题，题与题之间空一行：

1. （考察知识点：XXX）题目描述
A. 选项内容
B. 选项内容
C. 选项内容
D. 选项内容

2. ...
最后单独一行输出正确答案：
【答案：BCDADBACAB】（10个连续字母，无空格）

规则：
1. 使用数字序号"1." "2." ... "10."，每题注明考察的知识点
2. 前5题考察概念理解，后5题考察应用和推理
3. 每题4个选项，有且只有1个正确答案
4. 不要任何开场白、结尾语、加粗标记"""},
        {"role": "user", "content": f"课程：{course_name}\n知识点：\n{context}\n\n请直接出10道选择题。"}
    ]


def build_feedback_prompt(question_context, student_answers):
    """Step 4: AI深度分析 — 详细学习计划"""
    return [
        {"role": "system", "content": """你是资深课程导师。学生刚完成10道选择题测试，请根据错题生成一份详细的学习诊断报告。

## 📊 成绩总览
- 正确率 X/10（XX%）
- 等级评定（优秀/良好/需努力/需重点突破）
- 一句话鼓励

## 📝 逐题解析
每一题（不论对错）都给出：
- ✅/❌ 判断
- 正确答案和解析

## 🔴 薄弱知识点诊断
列出薄弱知识点，每个说明：知识点名称、薄弱程度、补救建议

## 🗺️ 下一步学习计划
按48小时学习法框架分为三阶段

## 📋 复习优先级清单
按紧急程度排序的知识点列表

## 💡 学习技巧
给出3条具体的学习技巧或记忆方法

语气：教练口吻，既有专业分析又有温暖鼓励。"""},
        {"role": "user", "content": f"题目和选项：\n{question_context[:3500]}\n\n学生答案：\n{student_answers}\n\n请生成详细学习诊断报告。"}
    ]


def build_review_graph_prompt(wrong_kps, course_name):
    """生成复习图谱 Prompt：把错题涉及的知识点重组成小型知识图谱"""
    return [
        {"role": "system", "content": """你是课程教学助手。学生做错了题目，请针对错的题目涉及的知识点，生成一个小型复习知识图谱。

输出 JSON 格式：
{
  "knowledge_points": [
    {"kp_id": "review_001", "name": "知识点名", "type": "concept", "category": "复习", "difficulty": 2, "content": "详细复习要点（50-150字）", "attributes": {}}
  ],
  "relations": [
    {"from": "review_001", "to": "review_002", "type": "PREREQUISITE"}
  ]
}

要求：
1. kp_id 使用 review_ 前缀
2. content 要写清楚易错点、常见误区、正确理解
3. 关系要体现正确的学习顺序
4. 至少生成5个复习知识点"""},
        {"role": "user", "content": f"课程：{course_name}\n学生做错的知识点：{wrong_kps}\n请生成复习图谱。"}
    ]


# ============================================================
# 批量抽取专用 Prompt（长文档切分后使用）
# ============================================================

BATCH_EXTRACT_PROMPT_TEMPLATE = """
你是专业课程知识图谱构建专家。请从以下文档片段中抽取**细粒度知识点实体与实体关系**，严格依据原文。

【抽取要求】
1. 至少抽取10个知识点实体，至少5条关系；
2. 实体类型从以下选择：concept/formula/theorem/term/definition/property/example/experiment/algorithm/protocol/architecture/standard；
3. 关系类型从以下选择：CONTAINS/PREREQUISITE/DERIVES/COMPOSED_OF/DIFFERS_FROM/APPLIED_IN/EVOLVED_TO；
4. 输出标准JSON格式，kp_id使用 "kp_xxx" 格式，content控制在100字以内；
5. 只输出JSON，不要任何额外文字。

文档片段：
{text}
"""


# ============================================================
# 兼容旧版接口（如果其他地方引用了 build_extraction_prompt）
# ============================================================

def build_extraction_prompt(text):
    """兼容旧版：构建知识抽取 Prompt（直接使用 EXTRACT_PROMPT_TEMPLATE）"""
    return [
        {"role": "system", "content": EXTRACT_PROMPT_TEMPLATE.replace("{text}", text[:8000])},
        {"role": "user", "content": "请从以上文档内容中提取知识点和关系，只输出JSON。"}
    ]