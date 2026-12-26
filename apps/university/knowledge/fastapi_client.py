"""
FastAPI RAG 服务客户端
统一调用 FastAPI 的 /ask, /ask_direct, /extract, /extract_from_file 接口
"""
import json
import urllib.request
import urllib.error
from django.conf import settings

# 可在 settings.py 中配置，默认为本地 FastAPI 服务地址
SERVICE_URL = getattr(settings, 'AI_SERVICE_URL', 'http://127.0.0.1:8001')


def is_available():
    """检查 FastAPI 服务是否可达（快速超时 2 秒）"""
    try:
        req = urllib.request.Request(f"{SERVICE_URL}/health")
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def ask_question(question: str) -> dict:
    """
    调用 /ask（RAG 增强问答）
    返回格式：{"code": 200, "answer": "...", "references": [...], "source_count": N}
              或 {"error": "..."}
    """
    try:
        body = json.dumps({"question": question}).encode('utf-8')
        req = urllib.request.Request(
            f"{SERVICE_URL}/ask",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get("code") == 200:
                return data
            return {"error": data.get("answer", "未知错误")}
    except Exception as e:
        return {"error": f"FastAPI 服务调用失败: {str(e)}"}


def ask_direct(question: str) -> dict:
    """直接调用 LLM（无 RAG），可用于对比测试"""
    try:
        body = json.dumps({"question": question}).encode('utf-8')
        req = urllib.request.Request(
            f"{SERVICE_URL}/ask_direct",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get("code") == 200:
                return data
            return {"error": data.get("answer", "未知错误")}
    except Exception as e:
        return {"error": str(e)}


def extract_knowledge(text: str, course_id: str = "default") -> dict:
    """
    调用 /extract 抽取知识点和关系
    返回：{"knowledge_points": [...], "relations": [...]} 或 {"error": "..."}
    """
    try:
        body = json.dumps({"text": text, "course_id": course_id}).encode('utf-8')
        req = urllib.request.Request(
            f"{SERVICE_URL}/extract",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get("code") == 200:
                return data.get("data", {})
            return {"error": data.get("data", {}).get("error", "未知错误")}
    except Exception as e:
        return {"error": str(e)}


def extract_from_file(file_bytes: bytes, filename: str) -> dict:
    """
    上传文件给 FastAPI 解析并抽取知识点
    返回：{"knowledge_points": [...], "relations": [...]} 或 {"error": "..."}
    """
    try:
        import uuid
        boundary = f"----FormBoundary{uuid.uuid4().hex[:16]}"
        body = b''
        body += f'--{boundary}\r\n'.encode('utf-8')
        body += f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode('utf-8')
        body += b'Content-Type: application/octet-stream\r\n\r\n'
        body += file_bytes
        body += f'\r\n--{boundary}--\r\n'.encode('utf-8')

        req = urllib.request.Request(
            f"{SERVICE_URL}/extract_from_file",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get("code") == 200:
                return data.get("data", {})
            return {"error": data.get("data", {}).get("error", "未知错误")}
    except Exception as e:
        return {"error": str(e)}