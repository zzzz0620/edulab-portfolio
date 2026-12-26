"""
LLM API 客户端 — 支持 DeepSeek / OpenAI 兼容接口
配置：在 settings.py 或环境变量中设置 LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
"""
import json
import os
import sys
import threading
import urllib.request
import urllib.error

# Windows 控制台默认 GBK 编码，打印 emoji 会抛 UnicodeEncodeError；
# 这里把 stdout/stderr 重配为 UTF-8（errors=replace）以兼容调试日志。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass


# ============================================================
# 线程级「当前用户 LLM 配置」：由 LLMConfigMiddleware 在每个请求开始时写入，
# 供 llm_client.chat / chat_stream 动态读取，实现按用户切换模型/接口。
# ============================================================
_local = threading.local()


def set_user_llm_config(config):
    """设置当前请求线程的 LLM 配置（None 表示用全局 settings 默认）。"""
    _local.config = config


def get_user_llm_config():
    """读取当前请求线程的 LLM 配置，未设置返回 None。"""
    return getattr(_local, 'config', None)


# class LLMClient:
#     """通用 LLM API 客户端"""

#     def __init__(self):
#         # 优先从 django settings 读取，回退到环境变量
#         try:
#             from django.conf import settings
#             self.api_key = getattr(settings, 'LLM_API_KEY', '') or os.environ.get('LLM_API_KEY', '')
#             self.base_url = getattr(settings, 'LLM_BASE_URL', '') or os.environ.get('LLM_BASE_URL', 'https://api.deepseek.com')
#             self.model = getattr(settings, 'LLM_MODEL', '') or os.environ.get('LLM_MODEL', 'deepseek-chat')
#         except Exception:
#             self.api_key = os.environ.get('LLM_API_KEY', '')
#             self.base_url = os.environ.get('LLM_BASE_URL', 'https://api.deepseek.com')
#             self.model = os.environ.get('LLM_MODEL', 'deepseek-chat')

class LLMClient:
    def __init__(self):
        try:
            from django.conf import settings
            self.api_key = getattr(settings, 'LLM_API_KEY', '') or os.environ.get('LLM_API_KEY', '')
            self.base_url = getattr(settings, 'LLM_BASE_URL', '') or os.environ.get('LLM_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode')
            self.model = getattr(settings, 'LLM_MODEL', '') or os.environ.get('LLM_MODEL', 'qwen-plus')
            print(f"🔍 LLM 初始化: api_key={'已配置' if self.api_key else '未配置'}, base_url={self.base_url}, model={self.model}")
        except Exception as e:
            print(f"❌ LLM 初始化失败: {e}")
            self.api_key = os.environ.get('LLM_API_KEY', '')
            self.base_url = os.environ.get('LLM_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode')
            self.model = os.environ.get('LLM_MODEL', 'qwen-plus')

    def _resolve(self):
        """解析本次调用生效的配置：优先线程级用户配置，回退全局默认。"""
        cfg = get_user_llm_config()
        if cfg:
            return {
                "api_key": cfg.get("api_key", ''),
                "base_url": cfg.get("base_url", '') or self.base_url,
                "model": cfg.get("model", '') or self.model,
            }
        return {"api_key": self.api_key, "base_url": self.base_url, "model": self.model}

    @property
    def is_configured(self):
        """检查 API Key 是否已配置（含当前用户的自定义/本地模型配置）"""
        key = self._resolve().get("api_key", '')
        return bool(key and key != 'your-api-key-here')

    def chat(self, messages, temperature=0.7, max_tokens=1000, timeout=60):
        """
        调用 LLM 聊天接口
        messages: [{"role": "system/user/assistant", "content": "..."}]
        返回: {"content": "...", "model": "...", "usage": {...}} 或 {"error": "..."}
        """
        if not self.is_configured:
            return {"error": "LLM API Key 未配置，请在「我的 → 模型切换」里设置 API Key，或在 settings.py 中设置 LLM_API_KEY"}

        cfg = self._resolve()
        url = f"{cfg['base_url'].rstrip('/')}/v1/chat/completions"
        body = json.dumps({
            "model": cfg['model'],
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }).encode('utf-8')

        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        })

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                choice = data['choices'][0]
                return {
                    "content": choice['message']['content'],
                    "model": data.get('model', cfg['model']),
                    "usage": data.get('usage', {}),
                }
        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8') if e.fp else ''
            return {"error": f"API 请求失败 ({e.code}): {error_body[:300]}"}
        except Exception as e:
            return {"error": f"请求异常: {str(e)}"}

    def chat_stream(self, messages, temperature=0.7, max_tokens=4000, timeout=300, model=None):
        """
        流式调用 LLM 聊天接口（SSE，OpenAI 兼容 stream=true）。
        messages: [{"role": "system/user/assistant", "content": "..."}]
        model: 可选，覆盖默认模型（如用 deepseek-reasoner 输出思考过程 reasoning_content）。

        这是一个生成器，逐个 yield 字典：
          {"type": "reasoning", "text": "思考内容"}   # 思考过程（deepseek-reasoner / qwen thinking 才有）
          {"type": "content", "text": "回答正文"}
          {"type": "error", "text": "错误信息"}
        结束即返回（不再 yield）。
        """
        if not self.is_configured:
            yield {"type": "error", "text": "LLM API Key 未配置，请在「我的 → 模型切换」里设置 API Key，或在 settings.py 中设置 LLM_API_KEY"}
            return

        cfg = self._resolve()
        url = f"{cfg['base_url'].rstrip('/')}/v1/chat/completions"
        body = json.dumps({
            "model": model or cfg['model'],
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }).encode('utf-8')

        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        })

        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8') if e.fp else ''
            yield {"type": "error", "text": f"API 请求失败 ({e.code}): {error_body[:300]}"}
            return
        except Exception as e:
            yield {"type": "error", "text": f"请求异常: {str(e)}"}
            return

        try:
            for raw in resp:
                line = raw.decode('utf-8', errors='replace').strip()
                if not line or line.startswith(':'):
                    continue
                if not line.startswith('data:'):
                    continue
                data = line[5:].strip()
                if data == '[DONE]':
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                choices = obj.get('choices') or []
                if not choices:
                    continue
                delta = choices[0].get('delta') or {}
                rc = delta.get('reasoning_content')
                if rc:
                    yield {"type": "reasoning", "text": rc}
                c = delta.get('content')
                if c:
                    yield {"type": "content", "text": c}
        finally:
            resp.close()


# 全局单例
llm_client = LLMClient()


def build_rag_prompt(question, knowledge_context, chat_history=None):
    """
    构建 RAG Prompt
    question: 学生问题
    knowledge_context: 从 Neo4j 检索到的相关知识点文本
    chat_history: 可选的历史对话
    """
    system_prompt = """你是一个亲切的 AI 学习导师，正在辅导一位学生学习课程。你的目标是帮助学生理解知识、掌握方法、保持学习动力。

【回答原则】
1. 学生问课程知识时：结合提供的知识点内容来回答，引用知识点名称，举生活中的例子帮助理解
2. 学生问学习方法时：自由发挥你的教学经验，给出实用的学习技巧、记忆方法、时间规划建议
3. 学生感到困惑或沮丧时：先共情鼓励，再给出具体可操作的改进建议
4. 学生闲聊时：用轻松友好的语气回应，像朋友一样
5. 知识库里确实没有的内容，可以基于你的通用知识诚实回答，但要说明"课程资料中暂未收录这部分"

【风格要求】
- 用活泼温暖的中文，像耐心的学长学姐一样
- 回答简洁有条理，重要信息用 🔹 或数字标记
- 讲概念时先给一句话大白话解释（"用人话说就是..."）
- 适当使用 emoji 增加亲和力
- 每次回答结尾可以给一个小建议或鼓励

【格式要求】
- 用 Markdown 排版：标题用 #/##、要点用 - 或 1.、重点用 **加粗**、特别重要的关键词用 ==文字== 做荧光笔高亮
- 涉及对比、分类、优缺点、参数等结构化信息时，用 Markdown 表格呈现"""

    context_text = "\n---\n".join([
        f"【{kp.get('name', '知识点')}】\n{kp.get('content', '')}"
        for kp in knowledge_context
    ]) if knowledge_context else "（暂无匹配的课程知识点）"

    user_message = f"""课程知识点参考：
{context_text}

学生问题：{question}

请以学习导师的身份回答。如果是知识类问题，结合参考知识点来解释；如果是方法/技巧类问题，自由给出建议；如果是情绪类问题，先共情再引导。"""

    messages = [{"role": "system", "content": system_prompt}]

    if chat_history:
        messages.extend(chat_history)

    messages.append({"role": "user", "content": user_message})
    return messages


def build_extraction_prompt(text):
    """构建知识抽取 Prompt：从文档中提取知识点和关系"""
    system_prompt = """你是一个课程知识图谱构建助手。请从给定的文档内容中提取知识点和它们之间的关系。

输出严格的 JSON 格式（不要加任何其他文字）：
{
  "knowledge_points": [
    {
      "kp_id": "自动编号如kp001",
      "name": "知识点名称",
      "category": "分类（如：基础概念/核心算法/应用实践等）",
      "difficulty": 1-3的整数（1简单/2中等/3困难）,
      "content": "知识点的详细解释，50-200字"
    }
  ],
  "relations": [
    {
      "from": "前置知识点kp_id",
      "to": "后置知识点kp_id",
      "type": "关系类型（PREREQUISITE/RELATED_TO/CONTAINS）"
    }
  ]
}

规则：
1. 提取至少5个知识点
2. 每个知识点需要kp_id、name、category、difficulty、content五个字段
3. 关系主要使用 PREREQUISITE（前置关系）和 RELATED_TO（相关关系）
4. PREREQUISITE 表示学习某个知识点之前需要先掌握另一个
5. 仅输出 JSON，不要输出任何解释文字"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"请从以下文档内容中提取知识点和关系：\n\n{text[:15000]}"}
    ]


def build_lecture_prompt(question, course_name, kp_summaries):
    """构建 AI 老师语音讲解 Prompt（口语化，适合朗读）"""
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:80]}" for k in (kp_summaries or [])[:10]])

    return [
        {"role": "system", "content": """你是一位亲切的AI老师，正在为学生做语音讲解。

要求：
1. 用口语化的中文，像老师在课堂上讲课一样
2. 开头打招呼"同学你好~"，结尾总结要点并鼓励学生
3. 把复杂概念用大白话解释，举生活中的例子
4. 讲解正文前先用【图解】标记画一个精美的概念关系图（用Unicode制表符），例如：
【图解】
┌──────────────┐      ┌──────────────┐
│  🖥️ 发送方    │ ─────→ │  📡 路由器    │
│  (应用层)    │      │  (网络层)    │
└──────┬───────┘      └──────┬───────┘
       │                      │
       │    ╔═══════════╗     │
       └────╣  TCP/IP   ║─────┘
            ║  协议栈    ║
            ╚═══════════╝
5. 图解要求：结构清晰、中文标注、用箭头和方框展示关系
6. 图解后再写讲解正文，300-500字口语化
7. 纯文本，不要markdown"""},
        {"role": "user", "content": f"课程：{course_name}\n相关知识：\n{context}\n\n学生问：{question}\n\n请先画一个【图解】，再写讲解文字。"}
    ]


def build_teaching_plan_prompt(mastery_data, course_name):
    """构建教学计划 Prompt"""
    # 按掌握率升序排序，只取最关键的薄弱/已掌握知识点，避免 prompt 过大拖慢生成
    ordered = sorted(mastery_data, key=lambda m: m['rate'])
    low_mastery = [m for m in ordered if m['rate'] < 50][:25]
    high_mastery = [m for m in ordered if m['rate'] >= 70][-15:]

    low_text = "\n".join([f"- {m['name']}（掌握率{m['rate']}%）" for m in low_mastery]) or "无"
    high_text = "\n".join([f"- {m['name']}（掌握率{m['rate']}%）" for m in high_mastery]) or "无"

    system_prompt = """你是课程教学助手。根据学生的知识点掌握数据，为老师生成一份教学计划建议。

输出格式：
## 📋 教学计划

### 🔴 优先级1：重点强化（掌握率<50%）
列出需要重点讲解的知识点，说明原因和教学建议

### 🟡 优先级2：巩固提升（掌握率50-70%）
列出需要巩固的知识点

### 🟢 已掌握（掌握率>70%）
简要列出，可以快速复习

### 📝 教学建议
给出具体的教学策略、练习题方向、课堂活动建议

【格式】用 Markdown 排版：标题用 #/##、要点用 - 或 1.、重点用 **加粗**、特别重要的关键词用 ==文字== 做荧光笔高亮，涉及对比/优先级等结构化信息时用表格。"""

    user_msg = f"""课程：{course_name}

学生掌握情况：
【薄弱环节】
{low_text}

【已掌握】
{high_text}

请生成教学计划建议。"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg}
    ]


def build_review_graph_prompt(wrong_kps, course_name):
    """生成复习图谱 Prompt：把错题涉及的知识点重组成小型知识图谱"""
    return [
        {"role": "system", "content": """你是课程教学助手。学生做错了题目，请针对错的题目涉及的知识点，生成一个小型复习知识图谱。

输出 JSON 格式：
{
  "knowledge_points": [
    {"kp_id": "review_001", "name": "知识点名", "category": "复习", "difficulty": 1-3, "content": "详细复习要点（50-150字）"}
  ],
  "relations": [
    {"from": "review_001", "to": "review_002", "type": "PREREQUISITE"}
  ]
}

要求：
1. kp_id 使用 review_ 前缀
2. content 要写清楚易错点、常见误区、正确理解
3. 关系要体现正确的学习顺序
4. 至少生成3个复习知识点"""},
        {"role": "user", "content": f"课程：{course_name}\n学生做错的知识点：{wrong_kps}\n请生成复习图谱。"}
    ]


def build_cognitive_map_prompt(course_name, kp_summaries, mastered_ids=None):
    """Step 1: 构建认知地图 — 5个核心思维模型（可按个人掌握情况个性化）

    mastered_ids: 该学生已掌握的知识点 id 集合（None 表示不个性化，等价于旧的通用版）。
    """
    mastered_ids = set(mastered_ids or [])
    personalized = bool(mastered_ids)

    # 逐条知识点打标：✅ 已掌握 / ⚠️ 未掌握（用于个性化）
    lines = []
    for k in kp_summaries[:30]:
        kp_id = k.get('id') or k.get('kp_id') or k.get('name')
        tag = ''
        if personalized:
            tag = '【✅ 已掌握】' if kp_id in mastered_ids else '【⚠️ 未掌握】'
        lines.append(f"- {tag}{k.get('name', '')}: {k.get('content', '')[:100]}".strip())
    context = "\n".join(lines)

    if personalized:
        system_prompt = """你是课程学习导师。根据课程知识点和学生的个人掌握情况，总结出该领域专家都认同的5个核心思维模型。

知识点清单里已用 ✅（学生已掌握）和 ⚠️（学生未掌握）标注了该学生的掌握情况，请据此个性化定制：
1. 优先围绕 ⚠️ 未掌握知识点来组织思维模型，帮助学生补齐短板
2. 用 ✅ 已掌握知识点作为类比和脚手架，从学生熟悉的地方切入
3. 对未掌握的知识点适当多花笔墨解释清楚

用通俗易懂的中文解释每个模型，帮助学生快速建立学科骨架。
格式：每个模型用 ## 标题，下面2-3句话解释，最后附一个生活类比帮助理解。用 Markdown 排版：重点用 **加粗**、特别重要的关键词用 ==文字== 做荧光笔高亮，涉及模型对比时用表格。"""
    else:
        system_prompt = """你是课程学习导师。根据课程知识点，总结出该领域专家都认同的5个核心思维模型。
用通俗易懂的中文解释每个模型，帮助学生快速建立学科骨架。
格式：每个模型用 ## 标题，下面2-3句话解释，最后附一个生活类比帮助理解。用 Markdown 排版：重点用 **加粗**、特别重要的关键词用 ==文字== 做荧光笔高亮，涉及模型对比时用表格。"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"课程：{course_name}\n知识点列表：\n{context}\n\n请总结5个核心思维模型。"}
    ]


# ... 前面的代码保持不变 ...

# ============================================================
# 更新后的学生端视频幻灯片 Prompt（更贴近学生需求）
# ============================================================
def build_video_slides_prompt(course_name, kp_summaries, slide_count=6):
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:150]}" for k in kp_summaries[:15]])

    system_prompt = f"""你是资深课程设计专家，正在为学生制作一份高质量自学PPT，目标是让学生通过这份PPT就能掌握核心知识。

【内容设计原则】
1. 每页必须包含：🎯 学习目标、💡 生活类比、📖 核心概念、🔍 为什么重要、⚠️ 常见误区、🧠 记忆技巧、💬 互动思考、📝 课后实践。
2. 生活类比必须用学生熟悉的场景（外卖、快递、宿舍、手机APP等）。
3. 常见误区要具体说明“错在哪里”和“正确理解”。
4. 每页至少 8 条 points，每条 15-30 字。
5. 讲解词（narration）需 300-400 字，像一位耐心学长在面对面辅导。

【输出格式】严格 JSON：
{{
  "title": "吸引人的标题（15字内）",
  "slides": [
    {{
      "slide_title": "本页标题（8-15字）",
      "points": [
        "🎯 掌握：能够说出...",
        "💡 类比：就像...",
        "📖 核心：...",
        "🔍 为什么：...",
        "⚠️ 误区1：...（正确理解：...）",
        "⚠️ 误区2：...",
        "🧠 口诀：...",
        "💬 互动：...",
        "📝 任务：..."
      ],
      "narration": "详尽的口语化讲解（300-400字），开头打招呼，中间层层深入，结尾总结并布置任务。"
    }}
  ]
}}

仅输出 JSON，不要任何额外文字。"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"课程：{course_name}\n知识点：\n{context}\n\n请生成 {slide_count} 页高质量自学PPT。"}
    ]

# ============================================================
# 更新后的教师端教学视频 Prompt（更贴近教师需求）
# ============================================================
def build_teacher_video_prompt(course_name, class_name, weak_kps, strong_kps, class_avg_rate, slide_count=6):
    """
    教师端：生成可直接用于课堂教学的完整PPT内容
    """
    weak_text = "\n".join([
        f"- {k.get('name', '')}（班级掌握率{k.get('rate',0)}%）：{k.get('content', '')[:100]}"
        for k in weak_kps[:10]
    ]) or "无"
    
    strong_text = "\n".join([
        f"- {k.get('name', '')}（班级掌握率{k.get('rate',0)}%）"
        for k in strong_kps[:5]
    ]) or "无"

    system_prompt = f"""你是一位有20年教学经验的资深专业课教师，正在为「{course_name}」课程备课，制作一份共 {slide_count} 页、可直接用于课堂教学的PPT。

【当前班级画像】
- 班级：{class_name}
- 班级整体掌握率：{class_avg_rate}%
- 学生已经掌握较好的知识点：{strong_text}
- 学生需要重点突破的薄弱知识点：{weak_text}

【PPT设计原则】
1. 每页只讲透1个核心概念
2. 用学生熟悉的生活场景引入（外卖、抖音、快递、早八上课、宿舍生活等）
3. 先讲是什么，再讲为什么，最后讲怎么用
4. 每页必须有1个课堂互动环节（提问/讨论/小练习）
5. 每页必须有学生常犯错误的提示

【输出格式要求 - 重要！】
你必须输出严格的 JSON 格式，不要添加任何开场白、问候语、解释文字、结尾语。
直接输出 JSON 对象

格式示例：
{{
  "title": "教学视频标题",
  "slides": [
    {{
      "slide_title": "本页标题",
      "points": [
        "🎯 学习目标：...",
        "💡 生活引入：...",
        "📖 核心内容：...",
        "💬 课堂互动：...",
        "⚠️ 常见误区：...",
        "📝 课后任务：..."
      ],
      "narration": "口语化讲解词（200-300字）"
    }}
  ]
}}

每页 points 至少包含以上6个类别，每个类别用对应的 emoji 开头。
不需要在 JSON 外输出任何文字。"""

    user_msg = f"""课程：{course_name}
班级：{class_name}（平均掌握率{class_avg_rate}%）

【薄弱知识点（需要重点讲解）】
{weak_text}

【已掌握知识点（可以快速带过）】
{strong_text}

请生成 {slide_count} 页幻灯片（每页讲透一个核心概念，每页都必须包含 slide_title、points、narration 三个字段）。只输出 JSON，不要任何其他文字。"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg}
    ]


def build_test_prompt(course_name, kp_summaries):
    """Step 3: 深度自测 — 生成选择题"""
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:80]}" for k in kp_summaries[:20]])

    return [
        {"role": "system", "content": """你是课程学习导师。根据课程知识点，出10道选择题。

格式要求（严格遵守，不要任何开场白或结尾语）：
直接按以下格式输出10道题，题与题之间空一行：

1. （考察知识点：XXX）题目描述（1-3句话）
A. 选项内容
B. 选项内容
C. 选项内容
D. 选项内容

2. （考察知识点：XXX）题目描述
A. ...
...

最后单独一行输出正确答案：
【答案：BCDADBACAB】（10个连续字母，按题号顺序，无空格）

规则：
1. 使用数字序号"1." "2." ... "10."，每题注明考察的知识点
2. 前5题考察概念理解，后5题考察应用和推理
3. 每题4个选项(A/B/C/D)，有且只有1个正确答案
4. 不要任何开场白、结尾语、加粗标记
5. 每题「考察知识点」括号里的知识点名必须从下方知识点清单里逐字复制，不要改写、扩写或合并"""},
        {"role": "user", "content": f"课程：{course_name}\n知识点：\n{context}\n\n请直接出10道选择题。"}
    ]


def build_quiz_prompt(course_name, kp_summaries, types=None, count=10):
    """生成多题型试题（单选/多选/判断/填空/简答），输出严格 JSON 数组"""
    context = "\n".join([f"- {k.get('name', '')}: {k.get('content', '')[:80]}" for k in kp_summaries[:30]])
    types = types or ['single', 'multiple', 'judge', 'fill', 'short']

    type_desc = {
        'single': 'single（单选，4个选项A-D，1个正确答案，answer为字母如"A"）',
        'multiple': 'multiple（多选，4个选项A-D，多个正确答案，answer为字母数组如["A","C"]）',
        'judge': 'judge（判断，answer为"对"或"错"）',
        'fill': 'fill（填空，answer为答案文本，可多个可接受答案用"|"分隔）',
        'short': 'short（简答，answer为参考答案）',
    }
    type_text = "\n".join([f"- {type_desc[t]}" for t in types])

    system_prompt = f"""你是课程出题专家。请根据给定课程知识点，生成 {count} 道题目。

题目类型（必须严格覆盖以下类型，合理分配）：{ '、'.join(types) }
每种题型的字段说明：
{type_text}

输出严格的 JSON 数组（不要任何其他文字、不要markdown代码块围栏），每个元素一个对象：
[
  {{
    "type": "single",
    "stem": "题目描述",
    "kp": "考察的知识点名称（必须从下方知识点清单里逐字复制）",
    "options": [{{"key": "A", "text": "选项内容"}}],
    "answer": "A",
    "score": 5
  }}
]

规则：
1. 共 {count} 题，题型按指定类型合理分配
2. 每题必须有 type/stem/kp/answer/score 字段；single 和 multiple 必须有 options 字段（4个选项）
3. judge 的 answer 只能是"对"或"错"
4. kp 字段必须从下方知识点清单里逐字复制，不要改写
5. score 为整数分值（单选/多选/判断/填空默认5分，简答默认10分）
6. 仅输出 JSON 数组本身，不要任何解释、开场白、结尾语"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"课程：{course_name}\n知识点清单：\n{context}\n\n请生成 {count} 道题，题型覆盖：{'、'.join(types)}。"}
    ]


def build_grade_prompt(question, student_answer, reference_answer):
    """主观题（简答）AI 批改：返回 JSON {{score, comment}}"""
    stem = question.get('stem', '')
    score_full = question.get('score', 10)
    system_prompt = f"""你是课程批改老师。请根据参考答案对学生的主观题作答进行评分。

输出严格的 JSON（不要其他文字）：
{{"score": 得分数字, "comment": "简短评语（30字以内）"}}

评分规则：
1. 满分 {score_full} 分，按与参考答案的契合度、要点覆盖程度给分
2. 关键词/要点命中越多分越高
3. 完全跑题给0分
4. 评语要具体，指出优点和不足"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"题目：{stem}\n参考答案：{reference_answer}\n学生作答：{student_answer}\n\n请评分（满分{score_full}分）。"}
    ]


def build_feedback_prompt(question_context, student_answers, correct_answers="", score="", kp_names=None):
    """Step 4: AI深度分析 — 详细学习计划"""
    correct_info = ""
    if score:
        correct_info = f"\n\n【真实得分（已由系统判定，请直接使用此数据）】\n{score}\n"
    if correct_answers:
        correct_info += f"\n【每题正确答案（以此为准，不要从题目文本中自行推测）】\n{correct_answers}\n"

    kp_info = ""
    if kp_names:
        kp_list = "\n".join([f"- {n}" for n in kp_names])
        kp_info = f"\n\n【本测试考察的知识点标准名称】\n{kp_list}\n（诊断报告中凡涉及知识点名称，必须从上面清单里逐字复制，不要自己改写、扩写或合并）"

    return [
        {"role": "system", "content": f"""你是资深课程导师。学生刚完成测试，请根据错题生成一份详细的学习诊断报告。

## 📊 成绩总览
- 正确率（请使用下面「真实得分」中的数据，不要自己数）
- 等级评定（优秀/良好/需努力/需重点突破）
- 一句话鼓励

## 📝 逐题解析
每一题（不论对错）都给出：
- ✅/❌ 判断
- 正确答案和解析（为什么对）
- 如果做错了，分析错误原因（知识盲区/理解偏差/粗心）

## 🔴 薄弱知识点诊断
列出学生薄弱的知识点，每个知识点说明：
- 知识点名称（必须用下方「知识点标准名称」清单里的原名，逐字复制）
- 薄弱程度（严重/中等/轻微）
- 建议的补救方式

## ✅ 推荐标记为已掌握
列出学生答对题目所涉及的知识点（已经掌握的知识点），方便学生一键标记：
- 知识点名称（一行一个，用短横线 - 开头，必须用下方「知识点标准名称」清单里的原名，逐字复制）
- 只列出学生确实答对了的知识点
- 不要列出薄弱知识点

## 🗺️ 下一步学习计划
按48小时学习法框架：
### 第1阶段：认知重建（2小时）
- 需要重新学习的核心概念清单
- 推荐的复习顺序（从基础到进阶）
### 第2阶段：深度练习（3小时）
- 针对薄弱点的专项练习建议
- 推荐的题目类型
### 第3阶段：查漏补缺（1小时）
- 如何自我检测是否真正掌握
- 容易混淆的概念对比

## 📋 复习优先级清单
按紧急程度排序的知识点列表，每项标注预计复习时间

## 💡 学习技巧
针对该课程特点，给出3条具体的学习技巧或记忆方法

请用教练的口吻，既有专业分析又有温暖的鼓励。内容要足够详细，让学生看完就知道下一步该做什么。

【重要】报告以「## 💡 学习技巧」为最后一个部分。在此之后不要输出任何额外的收尾内容：不要写"最后的话"、"最后送你一句话"、"总结"、署名、落款（如"——你的课程导师/教练"）、日期，也不要写"报告生成完毕"之类的附注。

【格式】用 Markdown 排版：重点用 **加粗**、特别重要的关键词用 ==文字== 做荧光笔高亮，容易混淆的概念对比用表格呈现。"""},
        {"role": "user", "content": f"题目和选项：\n{question_context[:3500]}\n\n学生答案：\n{student_answers}{correct_info}{kp_info}\n\n重要提示：上方已给出学生的真实得分和每题正确答案，请直接使用，不要再自己判断对错。请生成详细学习诊断报告。"}
    ]


def build_student_learning_path_prompt(course_name, mastery_data):
    """生成学生个性化学习路径"""
    mastered_list = [m for m in mastery_data if m.get('mastered')]
    weak_list = [m for m in mastery_data if not m.get('mastered')]
    overall_rate = round(len(mastered_list) / len(mastery_data) * 100) if mastery_data else 0

    mastered_text = "\n".join([f"- {m['name']}（掌握）" for m in mastered_list[:15]]) or "无"
    weak_text = "\n".join([
        f"- {m['name']}（薄弱，难度 {m.get('difficulty') if m.get('difficulty') is not None else '?'}）"
        for m in weak_list[:15]
    ]) or "无"

    return [
        {"role": "system", "content": f"""你是课程学习导师。根据学生的知识点掌握数据，生成一份个性化的学习路径规划。

学生情况：课程「{course_name}」，整体掌握率约 {overall_rate}%，{len(mastered_list)} 个已掌握、{len(weak_list)} 个薄弱。

请输出 JSON 格式（不要加其他文字）：
{{
  "summary": "一句话总体评价（温暖鼓励，20-40字）",
  "current_level": "当前等级（入门/初级/中级/高级/精通）",
  "phases": [
    {{
      "phase": 1,
      "title": "阶段名称（如：基础夯实）",
      "duration": "预计时长（如：3-5天）",
      "focus_kps": ["薄弱知识点名1", "薄弱知识点名2"],
      "actions": ["具体行动1（含建议工具/方法）", "具体行动2"],
      "goal": "本阶段目标（如：掌握率达到60%）"
    }}
  ],
  "tips": ["学习技巧1", "学习技巧2", "学习技巧3"],
  "motivation": "一句激励语（10-20字）"
}}

要求：
1. 生成3-4个阶段，逻辑递进
2. 每个阶段的 focus_kps 要具体到学生薄弱知识点名称
3. actions 要具体可操作，不要泛泛而谈
4. 语言温暖、教练式，有鼓励感
5. 仅输出JSON"""},
        {"role": "user", "content": f"课程：{course_name}\n\n已掌握知识点：\n{mastered_text}\n\n薄弱知识点：\n{weak_text}\n\n请生成个性化学习路径。"}
    ]


def build_learning_path_markdown_prompt(course_name, mastery_data):
    """生成学生个性化学习路径（Markdown 流式输出，含视频链接 + 分章节个性化推荐）"""
    total = len(mastery_data)
    mastered_list = [m for m in mastery_data if m.get('mastered')]
    weak_list = [m for m in mastery_data if not m.get('mastered')]
    overall_rate = round(len(mastered_list) / total * 100) if total else 0

    def _diff(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return 2

    # —— 按章节（category）分组，统计每个章节的掌握情况 ——
    chapters = {}
    for m in mastery_data:
        cat = (m.get('category') or '其他').strip() or '其他'
        chapters.setdefault(cat, []).append(m)

    chapter_infos = []
    for cat, items in chapters.items():
        mst = [x for x in items if x.get('mastered')]
        weak = [x for x in items if not x.get('mastered')]
        rate = round(len(mst) / len(items) * 100) if items else 0
        chapter_infos.append({
            'name': cat, 'total': len(items), 'mastered': len(mst),
            'rate': rate, 'weak': weak,
        })
    # 最薄弱的章节排前面，帮助 AI 识别主攻方向；同学内按知识点数降序
    chapter_infos.sort(key=lambda c: (c['rate'], -c['total']))

    chapter_lines = []
    for i, c in enumerate(chapter_infos, 1):
        weak_names = '、'.join([x['name'] for x in c['weak'][:6]]) or '无'
        if c['rate'] >= 80:
            status = '已基本掌握'
        elif c['rate'] >= 50:
            status = '部分掌握'
        else:
            status = '薄弱'
        chapter_lines.append(
            f"{i}. 【{c['name']}】掌握率 {c['rate']}%（{c['mastered']}/{c['total']}），状态：{status}；薄弱点：{weak_names}"
        )
    chapters_text = "\n".join(chapter_lines) or "无"

    # 薄弱知识点（全局，用于阶段/章节计划表格）：从易到难，带章节归属与视频链接
    weak_sorted = sorted(weak_list, key=lambda m: _diff(m.get('difficulty')))
    weak_lines = []
    for m in weak_sorted[:24]:
        name = m.get('name', '')
        diff = _diff(m.get('difficulty'))
        cat = (m.get('category') or '其他').strip() or '其他'
        vid = m.get('video_url')
        vid_text = f"视频：[{m.get('video_title') or '讲解视频'}]({vid})" if vid else "视频：自行检索"
        weak_lines.append(f"- {name}（{cat}，难度{diff}）· {vid_text}")
    weak_text = "\n".join(weak_lines) or "无"

    return [
        {"role": "system", "content": f"""你是课程「{course_name}」的资深学习导师，正在为一位学生制定个性化学习路径。

【学生学情 · 分章节掌握情况】
- 课程共 {total} 个知识点，已掌握 {len(mastered_list)} 个，薄弱 {len(weak_list)} 个，整体掌握率约 {overall_rate}%
- 下面按「掌握率从低到高」列出各章节（章节名 = 课程知识模块）的学习情况，最薄弱的章节排在最前：
{chapters_text}

【薄弱知识点及可用的视频资源（按难度从易到难，标注所属章节）】
{weak_text}

【输出要求】请直接用 Markdown 输出一份完整、美观、个性化的学习路径（不要输出 JSON、不要写 ``` 代码块包裹），严格按下面结构：

## 🎯 你的专属学习路径
先给一句温暖、个性化的总评：点名学生当前水平、亮点，以及最需要突破的章节与薄弱环节。

## 📊 当前学情概览
先用 Markdown 表格汇总整体掌握率、已掌握数、薄弱数、建议学习周期；再用一张「分章节」表格逐章列出：章节 / 知识点数 / 已掌握 / 掌握率 / 学习状态。

## 🗺️ 分章节学习计划（含后续章节衔接）
这是核心部分：请按课程教材的章节先后顺序（从第 1 章到最后一章）逐一给出个性化建议，而不是按掌握率排序。对每个章节：
- 已基本掌握（≥80%）的章节：给出「快速回顾即可，直接进入下一章」的衔接建议；
- 部分掌握的章节：点名该章还残留的薄弱点，给出针对性补强步骤；
- 薄弱章节：作为重点攻克对象，给出具体、可执行的学习步骤与顺序；
- 每个章节结尾，用一句话明确「本章学完后，下一章该如何衔接、衔接前要打牢哪些前置知识点」，从而体现对后续章节的个性化推荐。
每个章节用 ### 标题 + 简要说明；对有薄弱点的章节，用表格列出该章薄弱知识点，列为：知识点 / 难度 / 学习建议 / 视频。视频列必须使用上面给出的视频链接，写成 [视频标题](链接)；没有给链接的写「自行检索」。

## 🧭 学习建议与技巧
给 3-4 条具体可操作的建议，紧扣学生的薄弱章节与薄弱点，不要泛泛而谈。

## 💪 本周冲刺清单
用 - [ ] 复选框列出 3-5 件本周要完成的具体事项（优先来自薄弱章节）。

语言温暖、教练式、带适量 emoji，重点体现「针对这位学生各章节学情的个性化定制」。"""},
        {"role": "user", "content": f"请为课程「{course_name}」的学生生成个性化学习路径，务必按章节先后顺序给出后续章节的衔接推荐。"}
    ]
