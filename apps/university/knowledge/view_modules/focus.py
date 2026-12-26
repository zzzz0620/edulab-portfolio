"""专注计时、任务清单及专注统计接口。"""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone

from ..models import ChatMessage, FocusSession, FocusTask


# ================= 专注学习中心 =================

def _today_focus_minutes(user, today):
    """今日累计专注分钟数（含进行中会话的实时时长）"""
    sessions = FocusSession.objects.filter(user=user, start_time__date=today)
    now = timezone.now()
    total = 0
    for s in sessions:
        end = s.end_time or now
        total += max(0, (end - s.start_time).total_seconds())
    return round(total / 60)


def _ensure_energy_today(profile):
    """能量每日重置为 100（跨天自动恢复）"""
    today = timezone.localdate()
    if profile.energy_date != today:
        profile.energy = 100
        profile.energy_date = today
        profile.save(update_fields=['energy', 'energy_date'])


@login_required
def focus_overview(request):
    """专注学习中心总览：能量 / 专注时长 / 任务 / 练习 / 专注状态"""
    profile = request.user.userprofile
    _ensure_energy_today(profile)

    today = timezone.localdate()

    today_minutes = _today_focus_minutes(request.user, today)

    # 进行中的专注会话（刷新不清零）
    active_session = FocusSession.objects.filter(
        user=request.user, end_time__isnull=True
    ).order_by('-start_time').first()
    focus_active = active_session is not None
    start_time = int(active_session.start_time.timestamp()) if active_session else None

    # 今日任务完成：今日完成的 / 今日应做（今日创建 + 今日截止）
    today_tasks_done = FocusTask.objects.filter(user=request.user, completed_at__date=today).count()
    today_tasks_total = (
        FocusTask.objects.filter(user=request.user, created_at__date=today).count()
        + FocusTask.objects.filter(user=request.user, deadline__date=today).count()
    )

    # 今日练习次数（AI 问答响应次数，与 personal_stats 口径一致）
    today_practices = ChatMessage.objects.filter(
        user=request.user, role='assistant', created_at__date=today
    ).count()

    return JsonResponse({
        "energy": profile.energy,
        "today_minutes": today_minutes,
        "today_tasks_done": today_tasks_done,
        "today_tasks_total": today_tasks_total,
        "today_practices": today_practices,
        "focus_active": focus_active,
        "start_time": start_time,
    })


@login_required
def focus_start(request):
    """开始专注：记录起始时间（幂等，已有进行中会话则返回其起始时间）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    active = FocusSession.objects.filter(
        user=request.user, end_time__isnull=True
    ).order_by('-start_time').first()
    if active:
        return JsonResponse({"ok": True, "start_time": int(active.start_time.timestamp())})

    session = FocusSession.objects.create(user=request.user, start_time=timezone.now())
    return JsonResponse({"ok": True, "start_time": int(session.start_time.timestamp())})


@login_required
def focus_end(request):
    """结束专注：结算时长；连续专注 ≥45 分钟则能量下降"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    active = FocusSession.objects.filter(
        user=request.user, end_time__isnull=True
    ).order_by('-start_time').first()
    if not active:
        return JsonResponse({
            "ok": True,
            "today_minutes": _today_focus_minutes(request.user, timezone.localdate()),
            "energy": request.user.userprofile.energy,
        })

    active.end_time = timezone.now()
    active.save(update_fields=['end_time'])

    profile = request.user.userprofile
    _ensure_energy_today(profile)
    if active.duration_minutes() >= 45:
        profile.energy = max(0, profile.energy - 10)
        profile.save(update_fields=['energy'])

    return JsonResponse({
        "ok": True,
        "today_minutes": _today_focus_minutes(request.user, timezone.localdate()),
        "energy": profile.energy,
    })


@login_required
def focus_tasks(request):
    """任务清单（全部，前端按进行中/已完成分组并排序）"""
    tasks = FocusTask.objects.filter(user=request.user).order_by('-created_at')
    data = [{
        "id": t.id,
        "text": t.text,
        "done": t.done,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "deadline": t.deadline.isoformat() if t.deadline else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    } for t in tasks]
    return JsonResponse({"tasks": data})


@login_required
def focus_task_add(request):
    """新增任务（可选设定结束时间/截止时间）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    text = (request.POST.get("text") or "").strip()
    if not text:
        return JsonResponse({"error": "任务内容不能为空"}, status=400)
    if len(text) > 200:
        return JsonResponse({"error": "任务内容过长（≤200字）"}, status=400)

    from django.utils.dateparse import parse_datetime
    deadline_str = (request.POST.get("deadline") or "").strip()
    deadline = parse_datetime(deadline_str) if deadline_str else None

    task = FocusTask.objects.create(user=request.user, text=text, deadline=deadline)
    return JsonResponse({"ok": True, "task": {
        "id": task.id, "text": task.text, "done": task.done,
        "deadline": task.deadline.isoformat() if task.deadline else None,
    }})


@login_required
def focus_task_toggle(request):
    """勾选 / 取消完成任务"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        task = FocusTask.objects.get(id=request.POST.get("id"), user=request.user)
    except (FocusTask.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "任务不存在"}, status=404)

    done = request.POST.get("done") in ("1", "true", "True")
    task.done = done
    task.completed_at = timezone.now() if done else None
    task.save(update_fields=['done', 'completed_at'])
    return JsonResponse({"ok": True})


@login_required
def focus_task_delete(request):
    """删除任务"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        task = FocusTask.objects.get(id=request.POST.get("id"), user=request.user)
    except (FocusTask.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "任务不存在"}, status=404)
    task.delete()
    return JsonResponse({"ok": True})


@login_required
def focus_stats(request):
    """近 N 天任务完成统计（柱状图）"""
    from datetime import timedelta
    try:
        days = int(request.GET.get("days", 7))
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(days, 365))

    today = timezone.localdate()
    dates = []
    counts = []
    total = 0
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        c = FocusTask.objects.filter(user=request.user, completed_at__date=d).count()
        dates.append(d.strftime("%m-%d"))
        counts.append(c)
        total += c

    return JsonResponse({"dates": dates, "counts": counts, "total": total})


@login_required
def focus_timer_stats(request):
    """近 N 天专注时长统计（折线图，分钟/天）"""
    from datetime import timedelta
    try:
        days = int(request.GET.get("days", 7))
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(days, 365))

    today = timezone.localdate()
    by_day = {}
    for s in FocusSession.objects.filter(user=request.user, start_time__date__gte=today - timedelta(days=days - 1)):
        key = timezone.localtime(s.start_time).date()
        by_day[key] = by_day.get(key, 0) + s.duration_minutes()

    dates = []
    minutes = []
    total = 0
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        m = by_day.get(d, 0)
        dates.append(d.strftime("%m-%d"))
        minutes.append(m)
        total += m

    return JsonResponse({"dates": dates, "minutes": minutes, "total": total})


@login_required
def focus_sessions(request):
    """历史专注记录（最近若干条，含进行中会话）"""
    sessions = FocusSession.objects.filter(user=request.user).order_by('-start_time')[:20]
    data = [{
        "id": s.id,
        "start_time": s.start_time.isoformat() if s.start_time else None,
        "end_time": s.end_time.isoformat() if s.end_time else None,
        "minutes": s.duration_minutes(),
        "active": s.end_time is None,
    } for s in sessions]
    return JsonResponse({"sessions": data})
