"""文本预处理与知识融合工具：章节分割、段落清洗、知识点名称归一/别名消歧。

纯函数模块，不依赖 Django/Neo4j，便于单元测试与复用。
"""
import re

# 全角→半角映射（用于名称归一）
_FULLWIDTH = str.maketrans({
    'Ａ': 'A', 'Ｂ': 'B', 'Ｃ': 'C', 'Ｄ': 'D', 'Ｅ': 'E', 'Ｆ': 'F', 'Ｇ': 'G', 'Ｈ': 'H',
    'Ｉ': 'I', 'Ｊ': 'J', 'Ｋ': 'K', 'Ｌ': 'L', 'Ｍ': 'M', 'Ｎ': 'N', 'Ｏ': 'O', 'Ｐ': 'P',
    'Ｑ': 'Q', 'Ｒ': 'R', 'Ｓ': 'S', 'Ｔ': 'T', 'Ｕ': 'U', 'Ｖ': 'V', 'Ｗ': 'W', 'Ｘ': 'X',
    'Ｙ': 'Y', 'Ｚ': 'Z',
    'ａ': 'a', 'ｂ': 'b', 'ｃ': 'c', 'ｄ': 'd', 'ｅ': 'e', 'ｆ': 'f', 'ｇ': 'g', 'ｈ': 'h',
    'ｉ': 'i', 'ｊ': 'j', 'ｋ': 'k', 'ｌ': 'l', 'ｍ': 'm', 'ｎ': 'n', 'ｏ': 'o', 'ｐ': 'p',
    'ｑ': 'q', 'ｒ': 'r', 'ｓ': 's', 'ｔ': 't', 'ｕ': 'u', 'ｖ': 'v', 'ｗ': 'w', 'ｘ': 'x',
    'ｙ': 'y', 'ｚ': 'z',
    '０': '0', '１': '1', '２': '2', '３': '3', '４': '4', '５': '5', '６': '6', '７': '7',
    '８': '8', '９': '9',
    '　': ' ',
})

# 常见同义知识点别名 → 规范名（用于知识融合/消歧）
KP_ALIASES = {
    '主码': '主键',
    '主码约束': '主键约束',
    'primary key': '主键',
    '外码': '外键',
    'foreign key': '外键',
    '数据库管理系统': 'dbms',
    'dbms': 'dbms',
    '结构化查询语言': 'sql',
    'sql': 'sql',
    '中央处理单元': 'cpu',
    '中央处理器': 'cpu',
    'cpu': 'cpu',
    '算术逻辑单元': 'alu',
    'alu': 'alu',
    '主存': '主存储器',
    '内存': '主存储器',
}


def clean_text(text):
    """段落清洗：统一换行符、去行尾空白、折叠多余空行（保留段落结构）。"""
    if not text:
        return ''
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = [ln.rstrip() for ln in text.split('\n')]
    out = []
    blank = 0
    for ln in lines:
        if not ln.strip():
            blank += 1
            if blank <= 1:
                out.append('')
        else:
            blank = 0
            out.append(ln)
    return '\n'.join(out).strip()


_HEADING_PATTERNS = [
    re.compile(r'^第\s*[0-9一二三四五六七八九十百零]+\s*[章节篇部分]\s*[^\n]*$'),  # 第1章 / 第三章
    re.compile(r'^[0-9]+(?:\.[0-9]+){0,2}\s*[、．.．]\s*.+$'),                        # 1. / 1.1 / 1.1.1 标题
    re.compile(r'^[一二三四五六七八九十]+\s*[、．.．]\s*.+$'),                        # 一、标题
]


def _match_heading(stripped):
    """判断一行是否为章节标题，是则返回该行原文，否则返回空串。"""
    for pat in _HEADING_PATTERNS:
        if pat.match(stripped):
            return stripped
    return ''


def split_sections(text):
    """按章节标题把全文切分为 [{'title':..., 'content':...}, ...]。

    识别不到标题时返回单个「正文」section，保证总有结果。
    """
    if not text:
        return []
    lines = text.split('\n')
    sections = []
    cur_title = ''
    cur_lines = []

    def _flush():
        nonlocal cur_title, cur_lines
        content = clean_text('\n'.join(cur_lines))
        if content or cur_title:
            sections.append({'title': cur_title or '正文', 'content': content})

    for line in lines:
        stripped = line.strip()
        title = _match_heading(stripped)
        if title and len(title) <= 40:
            _flush()
            cur_title = title
            cur_lines = []
        else:
            cur_lines.append(line)
    _flush()

    if not sections:
        sections = [{'title': '', 'content': clean_text(text)}]
    return sections


def normalize_kp_name(name):
    """名称归一化：全角→半角、去首尾空白、转小写（用于匹配去重，不改展示名）。"""
    if not name:
        return ''
    return str(name).translate(_FULLWIDTH).strip().lower()


def canonical_kp_name(name):
    """归一化 + 同义别名映射，得到用于融合/消歧的规范名。"""
    n = normalize_kp_name(name)
    if not n:
        return n
    return KP_ALIASES.get(n, n)
