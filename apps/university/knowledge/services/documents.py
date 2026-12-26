"""课程资料及个人文档共用的文本提取函数。"""


def _parse_txt(file):
    content = file.read()
    for encoding in ['utf-8', 'gbk', 'gb2312', 'latin-1']:
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return content.decode('utf-8', errors='replace')


def _parse_pdf(file):
    import logging
    import shutil
    log = logging.getLogger('django')

    # 1. 优先用 pdfminer（中文支持最好）
    try:
        from pdfminer.high_level import extract_text
        file.seek(0)
        text = extract_text(file, codec='utf-8')
        if not text or len(text.strip()) < 50:
            file.seek(0)
            text = extract_text(file)
        if text and len(text.strip()) > 50:
            cleaned = text.encode('utf-8', errors='replace').decode('utf-8', errors='replace')
            return cleaned.strip()
    except Exception as e:
        log.warning(f'pdfminer failed: {e}')

    # 2. 回退 pdfplumber
    try:
        import pdfplumber
        file.seek(0)
        text_parts = []
        with pdfplumber.open(file) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
        if text_parts:
            result = '\n\n'.join(text_parts)
            if len(result.strip()) > 50:
                return result
    except Exception as e:
        log.warning(f'pdfplumber failed: {e}')

    # 3. PyPDF2
    try:
        from PyPDF2 import PdfReader
        file.seek(0)
        reader = PdfReader(file)
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        result = '\n\n'.join(text_parts)
        if len(result.strip()) > 50:
            return result
    except Exception as e:
        log.warning(f'PyPDF2 failed: {e}')

    # 4. OCR 兜底（仅当前面都失败且 Tesseract 已安装时才尝试）
    if shutil.which('tesseract') or shutil.which('tesseract.exe'):
        try:
            from pdf2image import convert_from_bytes
            import pytesseract
            file.seek(0)
            # 只 OCR 前 5 页，避免大 PDF 卡死
            images = convert_from_bytes(file.read(), first_page=1, last_page=5)
            text_parts = []
            for img in images:
                page_text = pytesseract.image_to_string(img, lang='chi_sim+eng')
                if page_text.strip():
                    text_parts.append(page_text.strip())
            if text_parts:
                return '\n\n'.join(text_parts)
        except Exception as e:
            log.warning(f'OCR fallback failed: {e}')
    else:
        log.warning('Tesseract not installed, skipping OCR fallback')

    return ''


def _parse_docx(file):
    from docx import Document
    doc = Document(file)
    text_parts = []
    # 1. 段落
    for para in doc.paragraphs:
        if para.text.strip():
            text_parts.append(para.text.strip())
    # 2. 表格中的文字
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text:
                    text_parts.append(cell_text)
    # 3. 页眉页脚
    for section in doc.sections:
        for para in section.header.paragraphs:
            if para.text.strip():
                text_parts.append(para.text.strip())
        for para in section.footer.paragraphs:
            if para.text.strip():
                text_parts.append(para.text.strip())
    return '\n'.join(text_parts)


def _extract_kp_names(text):
    import re
    suggestions = []
    lines = text.strip().split('\n')
    for line in lines:
        line = line.strip()
        if not line:
            continue
        match = re.match(r'^[\s]*((?:\d+[\.\)、]\s*)|(?:[一二三四五六七八九十]+[、．.]\s*)|(?:第[一二三四五六七八九十]+[章节])\s*)(.+)', line)
        if match:
            name = match.group(2).strip()
            if 2 <= len(name) <= 80:
                suggestions.append({"name": name, "source_line": line[:100]})
        elif '：' in line or ':' in line:
            parts = re.split(r'[：:]', line, maxsplit=1)
            left = parts[0].strip()
            if 2 <= len(left) <= 60:
                suggestions.append({"name": left, "source_line": line[:100]})

    seen = set()
    unique = []
    for s in suggestions:
        if s["name"] not in seen:
            seen.add(s["name"])
            unique.append(s)
    return unique[:10]
