"""个人文档、备忘录与文档 AI 解析接口。"""

import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone

from ..models import MemoNote, UserDocument
from ..services.documents import _parse_docx, _parse_pdf, _parse_txt
from ..services.formatting import _format_dt


# ===== 我的文档与笔记 =====
@login_required
def user_doc_upload(request):
    """上传文档（PDF / DOCX，单文件 ≤10MB）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    f = request.FILES.get("file")
    if not f:
        return JsonResponse({"error": "请选择要上传的文件"}, status=400)

    name = f.name.lower()
    if not (name.endswith(".pdf") or name.endswith(".docx")):
        return JsonResponse({"error": "仅支持 PDF / DOCX 格式"}, status=400)
    if f.size > 10 * 1024 * 1024:
        return JsonResponse({"error": "单文件不能超过 10MB"}, status=400)

    doc = UserDocument.objects.create(user=request.user, file=f, filename=f.name)
    return JsonResponse({"ok": True, "doc": {
        "id": doc.id,
        "filename": doc.filename,
        "url": doc.file.url if doc.file else '',
        "note": doc.note,
        "created_at": _format_dt(doc.created_at),
    }})


@login_required
def user_doc_list(request):
    """我的文件列表"""
    docs = UserDocument.objects.filter(user=request.user).order_by('-created_at')
    data = [{
        "id": d.id,
        "filename": d.filename,
        "url": d.file.url if d.file else '',
        "note": d.note,
        "created_at": _format_dt(d.created_at),
    } for d in docs]
    return JsonResponse({"docs": data})


@login_required
def user_doc_delete(request):
    """删除文档"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        doc = UserDocument.objects.get(id=request.POST.get("id"), user=request.user)
    except (UserDocument.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "文档不存在"}, status=404)
    if doc.file:
        doc.file.delete(save=False)
    doc.delete()
    return JsonResponse({"ok": True})


@login_required
def user_doc_save_note(request):
    """保存某文档的笔记"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        doc = UserDocument.objects.get(id=request.POST.get("id"), user=request.user)
    except (UserDocument.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "文档不存在"}, status=404)
    doc.note = request.POST.get("note", "")
    doc.save(update_fields=["note"])
    return JsonResponse({"ok": True, "note": doc.note})


# ===== 备忘录笔记 + AI文档解析 =====
@login_required
def memo_list(request):
    """备忘录列表：支持标题/内容搜索(q) + 时间筛选(period: today/week/month/all)"""
    from django.db.models import Q
    qs = MemoNote.objects.filter(user=request.user)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(content__icontains=q))
    period = request.GET.get("period", "all").strip()
    now = timezone.now()
    if period == "today":
        qs = qs.filter(created_at__date=now.date())
    elif period == "week":
        from datetime import timedelta
        qs = qs.filter(created_at__date__gte=(now - timedelta(days=7)).date())
    elif period == "month":
        from datetime import timedelta
        qs = qs.filter(created_at__date__gte=(now - timedelta(days=30)).date())

    qs = qs.order_by('-created_at')
    data = [{
        "id": m.id,
        "title": m.title,
        "content": m.content,
        "created_at": _format_dt(m.created_at),
        "updated_at": _format_dt(m.updated_at),
    } for m in qs]
    return JsonResponse({"memos": data})


@login_required
def memo_get(request):
    """获取单条备忘录完整内容（用于查看/编辑）"""
    try:
        m = MemoNote.objects.get(id=request.GET.get("id"), user=request.user)
    except (MemoNote.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "备忘录不存在"}, status=404)
    return JsonResponse({"memo": {
        "id": m.id,
        "title": m.title,
        "content": m.content,
        "created_at": _format_dt(m.created_at),
        "updated_at": _format_dt(m.updated_at),
    }})


@login_required
def memo_save(request):
    """新建或编辑备忘录（带 id 则编辑）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    title = request.POST.get("title", "").strip()
    content = request.POST.get("content", "")
    if not title:
        return JsonResponse({"error": "标题不能为空"}, status=400)

    memo_id = request.POST.get("id", "").strip()
    if memo_id:
        try:
            m = MemoNote.objects.get(id=memo_id, user=request.user)
        except (MemoNote.DoesNotExist, ValueError, TypeError):
            return JsonResponse({"error": "备忘录不存在"}, status=404)
        m.title = title
        m.content = content
        m.save(update_fields=["title", "content"])
    else:
        m = MemoNote.objects.create(user=request.user, title=title, content=content)

    return JsonResponse({"ok": True, "memo": {
        "id": m.id,
        "title": m.title,
        "content": m.content,
        "created_at": _format_dt(m.created_at),
        "updated_at": _format_dt(m.updated_at),
    }})


@login_required
def memo_delete(request):
    """删除备忘录"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        m = MemoNote.objects.get(id=request.POST.get("id"), user=request.user)
    except (MemoNote.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "备忘录不存在"}, status=404)
    m.delete()
    return JsonResponse({"ok": True})


@login_required
def ai_doc_parse(request):
    """AI文档解析：读取指定上传文档 → 提取文本 → LLM 生成摘要/章节要点/知识点列表"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    doc_id = request.POST.get("doc_id", "").strip()
    try:
        doc = UserDocument.objects.get(id=doc_id, user=request.user)
    except (UserDocument.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "文档不存在"}, status=404)

    # 1. 提取文本
    try:
        name = doc.filename.lower()
        doc.file.open('rb')
        try:
            if name.endswith(".pdf"):
                text = _parse_pdf(doc.file)
            elif name.endswith(".docx"):
                text = _parse_docx(doc.file)
            elif name.endswith(".txt"):
                text = _parse_txt(doc.file)
            else:
                return JsonResponse({"error": "不支持的格式，仅支持 PDF / DOCX"}, status=400)
        finally:
            doc.file.close()
    except Exception as e:
        return JsonResponse({"error": f"文档读取失败: {str(e)}"}, status=500)

    if not text or len(text.strip()) < 30:
        return JsonResponse({"error": "未能从文档中提取到有效文字（可能是扫描版 PDF）"}, status=400)

    # 2. 清洗 + 截取
    from ..text_process import clean_text
    try:
        cleaned = clean_text(text)
    except Exception:
        cleaned = text
    MAX_CHARS = 12000
    if len(cleaned) > MAX_CHARS:
        cleaned = cleaned[:MAX_CHARS]

    # 3. 调用 LLM
    from ..llm_client import llm_client
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM API Key 未配置"}, status=503)

    prompt = _build_doc_parse_prompt(cleaned)
    try:
        result = llm_client.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2000,
            timeout=60,
        )
    except Exception as e:
        return JsonResponse({"error": f"LLM 调用异常: {str(e)}"}, status=500)

    if "error" in result:
        return JsonResponse({"error": f"LLM 调用失败: {result['error']}"}, status=500)

    raw = result["content"].strip()
    # 清理 Markdown 包裹
    if raw.startswith("```json"):
        raw = raw[7:]
    elif raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return JsonResponse({"error": "AI 返回格式异常，请重试"}, status=500)

    summary = (data.get("summary") or "").strip()
    chapters = data.get("chapters") or []
    kps = data.get("kps") or []
    if not summary and not chapters and not kps:
        return JsonResponse({"error": "AI 未解析出有效内容，请重试"}, status=500)

    return JsonResponse({
        "ok": True,
        "filename": doc.filename,
        "summary": summary,
        "chapters": [{"title": c.get("title", "").strip(), "highlight": c.get("highlight", "").strip()} for c in chapters],
        "kps": [{"name": k.get("name", "").strip(), "content": k.get("content", "").strip()} for k in kps],
    })


def _build_doc_parse_prompt(text):
    return (
        "你是一位学习助手。请阅读下面的文档内容，输出一份结构化的文档解析结果。\n"
        "输出严格的 JSON 格式（不要加任何其他文字，不要 markdown 代码块围栏）：\n"
        "{\n"
        "  \"summary\": \"全文摘要（80-150字，概括文档核心内容）\",\n"
        "  \"chapters\": [\n"
        "    {\"title\": \"章节标题\", \"highlight\": \"该章节要点（1-2句话）\"}\n"
        "  ],\n"
        "  \"kps\": [\n"
        "    {\"name\": \"知识点名称\", \"content\": \"知识点简要解释（20-60字）\"}\n"
        "  ]\n"
        "}\n\n"
        "规则：\n"
        "1. summary 概括全文主旨\n"
        "2. chapters 提炼 2-6 个主要章节/主题，每个给出标题和要点\n"
        "3. kps 提取 3-8 个核心知识点\n"
        "4. 仅输出 JSON，不要任何解释文字\n\n"
        f"文档内容：\n{text}"
    )
