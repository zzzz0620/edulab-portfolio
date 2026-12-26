import os
import pdfplumber
import docx

def extract_text_from_pdf(pdf_path: str) -> str:
    """从PDF提取纯文本"""
    full_text = ""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    full_text += text + "\n"
        return full_text
    except Exception as e:
        return f"PDF解析失败: {str(e)}"

def extract_text_from_docx(docx_path: str) -> str:
    """从DOCX提取纯文本"""
    full_text = ""
    try:
        doc = docx.Document(docx_path)
        for para in doc.paragraphs:
            if para.text:
                full_text += para.text + "\n"
        return full_text
    except Exception as e:
        return f"Word解析失败: {str(e)}"

def extract_text_from_file(file_path: str) -> str:
    """根据后缀自动选择解析器"""
    if not os.path.exists(file_path):
        return f"文件不存在: {file_path}"
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return extract_text_from_pdf(file_path)
    elif ext == ".docx":
        return extract_text_from_docx(file_path)
    elif ext == ".txt":
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()
    else:
        return f"不支持的文件格式: {ext}"