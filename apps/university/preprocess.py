"""
文本预处理模块：专为计算机教材（PDF提取）优化
功能：去除版权水印、合并错误换行、精准识别章/节标题
"""
import re
import unicodedata

# ---------------------------- 1. 噪声过滤（针对这两本书） ----------------------------
def remove_noise_lines(text: str) -> str:
    """去除版权页、目录干扰、水印、页码等"""
    lines = text.split('\n')
    clean_lines = []
    
    # 定义要过滤的关键词（只要包含这些词，整行删除）
    noise_keywords = [
        '仅供个人科研教学使用', '图书在版编目', 'CIP数据', 'ISBN',
        '责任编辑', '责任校对', '封面设计', '版式设计',
        '版权所有', '侵权必究', '印刷', '经销', '出版发行',
        'http://', 'www.', '.com', '.cn',  # 网址
        '第六版前言', '内容简介',  # 这些是书籍附加页，不是正文知识
        '全国计算机等级考试', '十二五普通高等教育'
    ]
    
    for line in lines:
        stripped = line.strip()
        # 1. 过滤空行（但保留一个空行作为分隔，不影响）
        if not stripped:
            continue
        
        # 2. 过滤纯数字页码（如单独一行的 "361"）
        if re.match(r'^\s*\d+\s*$', stripped):
            continue
        
        # 3. 过滤包含噪音关键词的行
        is_noise = False
        for kw in noise_keywords:
            if kw in stripped:
                is_noise = True
                break
        if is_noise:
            continue
        
        # 4. 过滤表格线（如 +---+--- 或 | 开头但没中文的）
        if re.match(r'^[\+\-\|=\s]+$', stripped):
            continue
            
        clean_lines.append(line)
    
    return '\n'.join(clean_lines)


# ---------------------------- 2. 智能段落合并（修复PDF换行） ----------------------------
def merge_paragraphs(text: str) -> str:
    """
    将 PDF 中硬换行但语义未结束的行合并。
    策略：如果一行不以句号、问号、感叹号、冒号或引号结尾，且下一行不是标题，则合并。
    """
    lines = text.split('\n')
    merged = []
    buffer = []
    
    # 标题特征（用于判断是否需要强制换行）
    title_pattern = re.compile(r'^(第[一二三四五六七八九十百千万0-9]+章\s*.*?)$')  # 只匹配 "第X章")
    
    for line in lines:
        stripped = line.strip()
        if not stripped:
            # 遇到空行，如果 buffer 有内容则结束这一段
            if buffer:
                merged.append(''.join(buffer))
                buffer = []
            continue
        
        # 如果是明显的章节标题，独立成行
        if title_pattern.match(stripped):
            if buffer:
                merged.append(''.join(buffer))
                buffer = []
            merged.append(stripped)
            continue
        
        # 判断当前行是否语义结束（中文结束标点）
        if re.search(r'[。！？；："]$', stripped) or len(stripped) > 80:
            # 结束标点，结束当前段落
            buffer.append(stripped)
            merged.append(''.join(buffer))
            buffer = []
        else:
            # 未结束，加入缓冲区（不加换行，直接拼接）
            buffer.append(stripped)
    
    # 处理最后剩余的 buffer
    if buffer:
        merged.append(''.join(buffer))
    
    return '\n'.join(merged)


# ---------------------------- 3. 增强的章节分割 ----------------------------
def split_chapters(text: str) -> list:
    """
    按章节分割，返回 [{"title": "第1章 计算机系统概论", "content": "..."}, ...]
    只识别"第X章"格式，忽略"1.1"等小节编号
    """
    # 只匹配 "第X章"，不匹配 "1.1" 格式
    title_pattern = re.compile(r'^(第[一二三四五六七八九十百千万0-9]+章\s*.*?)$')

    lines = text.split('\n')
    chapters = []
    current_title = "前言"
    current_content = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # 检查是否为章节标题（只有"第X章"）
        if title_pattern.match(stripped):
            # 保存之前的章节
            if current_content:
                chapters.append({
                    "title": current_title,
                    "content": '\n'.join(current_content).strip()
                })
            # 开始新章节
            current_title = stripped
            current_content = []
        else:
            current_content.append(line)

    # 保存最后一个章节
    if current_content:
        chapters.append({
            "title": current_title,
            "content": '\n'.join(current_content).strip()
        })

    # 如果没检测到任何章节，回退
    if not chapters:
        chapters = [{"title": "全文", "content": text}]

    return chapters

# ---------------------------- 4. 对外统一接口 ----------------------------
def preprocess_document(text: str) -> dict:
    """
    主入口
    """
    # 1. 去除杂音
    text = remove_noise_lines(text)
    # 2. 合并换行
    text = merge_paragraphs(text)
    # 3. 章节分割
    chapters = split_chapters(text)
    
    # 4. 统计信息
    total_chars = sum(len(ch['content']) for ch in chapters)
    
    return {
        "cleaned_text": text,  # 完整清洗后的文本
        "chapters": chapters,
        "total_chapters": len(chapters),
        "estimated_tokens": total_chars // 2  # 粗略估算
    }