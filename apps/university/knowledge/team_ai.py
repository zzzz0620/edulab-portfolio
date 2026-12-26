"""
队友 AI 服务客户端 — 封装 OpenAPI 接口
服务地址: http://10.164.85.235:8000
"""
import json
import time
import urllib.request
import urllib.error

TEAM_AI_URL = "http://10.164.85.235:8000"

# 可达性探测缓存：队友服务不可达时，短时间内不再重复探测，避免每次请求白等 5 秒超时
_AVAIL_CACHE = {"ts": 0.0, "value": False}
_AVAIL_TTL = 60.0


def is_available():
    """检查队友服务是否可达（带缓存，失败/成功都缓存 60 秒）。"""
    now = time.time()
    if now - _AVAIL_CACHE["ts"] < _AVAIL_TTL:
        return _AVAIL_CACHE["value"]
    try:
        req = urllib.request.Request(f"{TEAM_AI_URL}/health")
        with urllib.request.urlopen(req, timeout=1) as resp:
            ok = resp.status == 200
    except Exception:
        ok = False
    _AVAIL_CACHE["ts"] = now
    _AVAIL_CACHE["value"] = ok
    return ok


def extract_knowledge(text: str, course_id: str = "default") -> dict:
    """
    调用队友 AI 抽取知识点和关系
    返回: {"code": 200, "data": {"knowledge_points": [...], "relations": [...]}} 或 {"error": "..."}
    """
    try:
        body = json.dumps({"text": text, "course_id": course_id}).encode('utf-8')
        req = urllib.request.Request(
            f"{TEAM_AI_URL}/extract",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return data.get("data", data)
    except urllib.error.HTTPError as e:
        error_body = e.read().decode('utf-8')[:300] if e.fp else ''
        return {"error": f"AI服务返回错误 ({e.code}): {error_body}"}
    except Exception as e:
        return {"error": f"连接AI服务失败: {str(e)}"}


def extract_from_file(file_bytes: bytes, filename: str) -> dict:
    """
    上传文件给队友 AI 解析+抽取
    返回: {"knowledge_points": [...], "relations": [...]} 或 {"error": "..."}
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
            f"{TEAM_AI_URL}/extract_from_file",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode('utf-8')[:300] if e.fp else ''
        return {"error": f"AI服务返回错误 ({e.code}): {error_body}"}
    except Exception as e:
        return {"error": f"连接AI服务失败: {str(e)}"}


def ask_question(question: str) -> dict:
    """
    调用队友 AI 的 RAG 问答
    返回: {"code": 200, "answer": "...", "references": [...], "source_count": N} 或 {"error": "..."}
    """
    try:
        body = json.dumps({"question": question}).encode('utf-8')
        req = urllib.request.Request(
            f"{TEAM_AI_URL}/ask",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get("code") == 200:
                return data
            return {"error": data.get("answer", "未知错误")}
    except urllib.error.HTTPError as e:
        error_body = e.read().decode('utf-8')[:300] if e.fp else ''
        return {"error": f"AI服务返回错误 ({e.code}): {error_body}"}
    except Exception as e:
        return {"error": f"连接AI服务失败: {str(e)}"}
