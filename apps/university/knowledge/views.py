import json
import os
import re
import asyncio
import tempfile
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, FileResponse, StreamingHttpResponse
from django.contrib.auth import login as auth_login, logout as auth_logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.conf import settings
from django.utils import timezone
from contextlib import contextmanager

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor


from .neo4j_client import Neo4jKnowledgeGraph
from .topic_map import build_hierarchy
from django.db.models import F, Count
from .models import UserProfile, Course, Classroom, ClassroomMember, ClassPost, ClassDocument, ChatMessage, StudentMastery, UserBadge, DailyCheckIn, LearningTask, TaskSubmission, WrongQuestion, GeneratedVideo, VideoRecommendation, KpVideoRecommendation, VideoLike, FocusSession, FocusTask, UserDocument, MemoNote
from .forms import BootstrapAuthenticationForm, BootstrapUserCreationForm

# 保留既有 URL 和外部导入入口；实现按职责放在子模块中。
from .permissions import admin_required, teacher_required
from .services.documents import _extract_kp_names, _parse_docx, _parse_pdf, _parse_txt
from .services.formatting import _format_dt
from .services.presentations import generate_pptx_bytes
from .view_modules.focus import (
    _ensure_energy_today, _today_focus_minutes,
    focus_end, focus_overview, focus_sessions, focus_start, focus_stats,
    focus_task_add, focus_task_delete, focus_task_toggle, focus_tasks,
    focus_timer_stats,
)
from .view_modules.documents import (
    _build_doc_parse_prompt, ai_doc_parse,
    memo_delete, memo_get, memo_list, memo_save,
    user_doc_delete, user_doc_list, user_doc_save_note, user_doc_upload,
)



# -------------------------- Neo4j 连接管理 --------------------------
@contextmanager
def get_graph_db():
    db = Neo4jKnowledgeGraph()
    try:
        yield db
    finally:
        db.close()


# -------------------------- 页面渲染视图 --------------------------
def index_page(request):
    """首页着陆页"""
    return render(request, "index.html")


def graph_page(request):
    """图谱全屏展示页"""
    return render(request, "graph_show.html")


def student_page(request):
    """学生端页面（所有人可访问）"""
    return render(request, "student.html")


@teacher_required
def teacher_page(request):
    """教师端页面（教师/管理员）"""
    return render(request, "teacher.html")


@login_required
def profile_page(request):
    """个人主页"""
    profile = request.user.userprofile
    role = profile.role

    # 等级/经验（与 user_level 同一套算法）
    mastered = StudentMastery.objects.filter(user=request.user).count()
    chats = ChatMessage.objects.filter(user=request.user).count()
    points = mastered * 10 + chats * 2
    if points < 20:
        level, lname = 1, '见习生 🌱'
    elif points < 100:
        level, lname = 2, '学习者 📚'
    elif points < 300:
        level, lname = 3, '探索者 🔍'
    elif points < 800:
        level, lname = 4, '进阶者 🚀'
    else:
        level, lname = 5, '大学者 🎓'

    # 我的班级
    if role in ['teacher', 'admin']:
        rooms = Classroom.objects.filter(teacher=request.user)
    else:
        rooms = Classroom.objects.filter(members__student=request.user)
    classrooms = [{
        "id": r.id, "name": r.name, "code": r.code,
        "teacher": r.teacher.username, "count": r.member_count(),
        "course_names": [c.name for c in r.courses.all()],
    } for r in rooms]

    # 打卡
    from datetime import timedelta
    today = timezone.now().date()
    checked_dates = list(DailyCheckIn.objects.filter(user=request.user, date__gte=today - timedelta(days=27)).values_list('date', flat=True))
    streak = 0
    d = today
    while DailyCheckIn.objects.filter(user=request.user, date=d).exists():
        streak += 1
        d -= timedelta(days=1)

    context = {
        "profile": profile,
        "role": role,
        "role_display": profile.get_role_display(),
        "level": level,
        "level_name": lname,
        "points": points,
        "total_mastered": mastered,
        "total_practices": chats,
        "badges_count": UserBadge.objects.filter(user=request.user).count(),
        "checkin_streak": streak,
        "checkin_total": DailyCheckIn.objects.filter(user=request.user).count(),
        "classrooms": classrooms,
        "my_rec_count": VideoRecommendation.objects.filter(user=request.user).count(),
        "pending_count": VideoRecommendation.objects.filter(status='pending').count() if role in ['teacher', 'admin'] else 0,
        "is_teacher": role in ['teacher', 'admin'],
        # LLM 模型切换表单回填
        "llm_provider": profile.llm_provider,
        "llm_api_key": profile.llm_api_key,
        "llm_base_url": profile.llm_base_url,
        "llm_model": profile.llm_model,
    }
    return render(request, "profile.html", context)


@login_required
def save_llm_config(request):
    """保存用户的 LLM 模型切换配置（默认 / 自定义 API / 本地模型）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    profile = request.user.userprofile
    provider = request.POST.get("provider", "default").strip()
    if provider not in ['default', 'custom', 'local']:
        return JsonResponse({"error": "无效的模型提供方"}, status=400)

    api_key = request.POST.get("api_key", "").strip()[:200]
    base_url = request.POST.get("base_url", "").strip()[:200]
    model = request.POST.get("model", "").strip()[:100]

    profile.llm_provider = provider
    if provider == 'default':
        profile.llm_api_key = ''
        profile.llm_base_url = ''
        profile.llm_model = ''
    else:
        if not base_url:
            return JsonResponse({"error": "请填写 API 地址"}, status=400)
        if provider == 'custom' and not api_key:
            return JsonResponse({"error": "请填写 API Key"}, status=400)
        if not model:
            return JsonResponse({"error": "请填写模型名"}, status=400)
        profile.llm_api_key = api_key
        profile.llm_base_url = base_url
        profile.llm_model = model
    profile.save()

    provider_display = dict(profile.LLM_PROVIDER_CHOICES).get(provider, provider)
    return JsonResponse({"ok": True, "msg": f"已切换为「{provider_display}」模型配置"})


@login_required
def update_avatar(request):
    """更换头像（emoji 或上传本地图片）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    profile = request.user.userprofile

    # 上传本地图片
    if request.FILES.get("image"):
        img = request.FILES["image"]
        if not getattr(img, "content_type", "").startswith("image/"):
            return JsonResponse({"error": "请上传图片文件"}, status=400)
        if img.size > 5 * 1024 * 1024:
            return JsonResponse({"error": "图片不能超过 5MB"}, status=400)
        profile.avatar_image = img
        profile.avatar = ""
        profile.save()
        return JsonResponse({"ok": True, "avatar": None, "avatar_image": profile.avatar_image.url})

    # emoji 头像（空字符串 = 恢复默认）
    avatar = request.POST.get("avatar", "").strip()[:20]
    profile.avatar = avatar
    profile.avatar_image = None
    profile.save()
    return JsonResponse({"ok": True, "avatar": avatar or None, "avatar_image": None})


@login_required
def update_account(request):
    """账号设置：修改用户名 / 修改密码"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    action = request.POST.get("action", "")

    if action == "username":
        username = request.POST.get("username", "").strip()
        if not username:
            return JsonResponse({"error": "用户名不能为空"}, status=400)
        if username == request.user.username:
            return JsonResponse({"ok": True, "msg": "用户名没有变化~"})
        if User.objects.filter(username=username).exclude(pk=request.user.pk).exists():
            return JsonResponse({"error": "该用户名已被占用"}, status=400)
        request.user.username = username
        request.user.save()
        return JsonResponse({"ok": True, "username": username, "msg": "✅ 用户名已更新"})

    if action == "password":
        old = request.POST.get("old_password", "")
        new = request.POST.get("new_password", "")
        if not request.user.check_password(old):
            return JsonResponse({"error": "旧密码不正确"}, status=400)
        if len(new) < 6:
            return JsonResponse({"error": "新密码至少 6 位"}, status=400)
        request.user.set_password(new)
        request.user.save()
        update_session_auth_hash(request, request.user)
        return JsonResponse({"ok": True, "msg": "✅ 密码已修改"})

    return JsonResponse({"error": "无效操作"}, status=400)


# -------------------------- 管理员视图 --------------------------
@admin_required
def admin_users_view(request):
    """用户管理页面"""
    profiles = UserProfile.objects.select_related('user').all().order_by('-user__date_joined')

    # 筛选
    role_filter = request.GET.get('role', '')
    status_filter = request.GET.get('status', '')
    search = request.GET.get('search', '')

    if role_filter:
        profiles = profiles.filter(role=role_filter)
    if status_filter == 'pending':
        profiles = profiles.filter(is_approved=False)
    elif status_filter == 'approved':
        profiles = profiles.filter(is_approved=True)
    if search:
        profiles = profiles.filter(user__username__icontains=search)

    # 统计
    total = UserProfile.objects.count()
    pending_count = UserProfile.objects.filter(is_approved=False).count()
    student_count = UserProfile.objects.filter(role='student').count()
    teacher_count = UserProfile.objects.filter(role='teacher').count()

    return render(request, "registration/admin_users.html", {
        "profiles": profiles,
        "total": total,
        "pending_count": pending_count,
        "student_count": student_count,
        "teacher_count": teacher_count,
        "current_role": role_filter,
        "current_status": status_filter,
        "current_search": search,
    })


@admin_required
def approve_user(request, user_id):
    """审核通过用户"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    profile = get_object_or_404(UserProfile, user_id=user_id)
    profile.is_approved = True
    profile.save()
    # 支持 JSON 和普通重定向两种响应
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({"ok": True, "username": profile.user.username})
    messages.success(request, f"✅ 已通过 {profile.user.username} 的审核~")
    return redirect('admin_users')


@admin_required
def batch_approve_users(request):
    """批量审核通过"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    ids = request.POST.get('ids', '')
    if not ids:
        messages.warning(request, "请选择要审核的用户")
        return redirect('admin_users')
    user_ids = [int(x) for x in ids.split(',') if x.strip().isdigit()]
    count = UserProfile.objects.filter(user_id__in=user_ids, is_approved=False).update(is_approved=True)
    messages.success(request, f"✅ 已批量通过 {count} 个用户的审核~")
    return redirect('admin_users')


@admin_required
def delete_user(request, user_id):
    """删除用户"""
    if request.method == "POST":
        user = get_object_or_404(User, id=user_id)
        # 不能删除自己
        if user == request.user:
            messages.error(request, "不能删除自己哦~")
        else:
            username = user.username
            user.delete()
            messages.success(request, f"🗑️ 已删除用户 {username}")
    return redirect('admin_users')


@admin_required
def admin_classroom_mastery(request):
    """管理员查看全部班级学生掌握情况"""
    rooms = Classroom.objects.filter(
        name__startswith='计算机'
    ).exclude(name__icontains='测试').order_by('name')

    student_usernames = [f'{i:03d}' for i in range(1, 101)]
    students = User.objects.filter(username__in=student_usernames).order_by('username')

    JIZU_TOTAL = 907
    DB_TOTAL = 513
    TOTAL_KPS = JIZU_TOTAL + DB_TOTAL

    from django.db.models import Count
    jizu_counts = dict(StudentMastery.objects.filter(
        user__in=students, course_id='course_计算机组成原理'
    ).values_list('user_id').annotate(c=Count('id')).values_list('user_id', 'c'))
    db_counts = dict(StudentMastery.objects.filter(
        user__in=students, course_id='course_数据库系统概论'
    ).values_list('user_id').annotate(c=Count('id')).values_list('user_id', 'c'))

    memberships = dict(ClassroomMember.objects.filter(
        student__in=students, classroom__in=rooms
    ).select_related('classroom').values_list('student_id', 'classroom__name'))

    student_data = []
    for student in students:
        jizu_count = jizu_counts.get(student.id, 0)
        db_count = db_counts.get(student.id, 0)
        overall_rate = round((jizu_count + db_count) / TOTAL_KPS * 100, 1)
        class_name = memberships.get(student.id, '-')

        student_data.append({
            'username': student.username,
            'class_name': class_name,
            'jizu_rate': round(jizu_count / JIZU_TOTAL * 100, 1),
            'db_rate': round(db_count / DB_TOTAL * 100, 1),
            'overall_rate': overall_rate,
        })

    student_data.sort(key=lambda x: x['overall_rate'], reverse=True)

    total_mastery = StudentMastery.objects.filter(
        user__in=students,
        course_id__in=['course_计算机组成原理', 'course_数据库系统概论']
    ).count()
    avg_rate = round(sum(s['overall_rate'] for s in student_data) / len(student_data), 1) if student_data else 0

    return render(request, 'registration/admin_classroom_mastery.html', {
        'rooms': rooms,
        'student_data': student_data,
        'total_students': len(students),
        'total_mastery': total_mastery,
        'avg_rate': avg_rate,
    })
# -------------------------- 认证视图 --------------------------
def login_view(request):
    """用户登录"""
    if request.method == "POST":
        form = BootstrapAuthenticationForm(data=request.POST)
        if form.is_valid():
            user = form.get_user()
            profile = user.userprofile

            # 检查审核状态
            if not profile.is_approved:
                messages.warning(
                    request,
                    f"⏳ 你的账号正在等待管理员审核，请耐心等待~（角色：{profile.get_role_display()}）"
                )
                return render(request, "registration/login.html", {"form": form})

            auth_login(request, user)
            messages.success(request, f"🎀 登录成功，{user.username}~")
            next_url = request.GET.get("next", settings.LOGIN_REDIRECT_URL)
            return redirect(next_url)
    else:
        form = BootstrapAuthenticationForm()
    return render(request, "registration/login.html", {"form": form})


def register_view(request):
    """用户注册"""
    if request.method == "POST":
        form = BootstrapUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            role = form.cleaned_data['role']

            # 更新角色和审核状态
            profile = user.userprofile
            profile.role = role
            if role == 'student':
                # 学生自动通过审核
                profile.is_approved = True
                profile.save()
                messages.success(request, "🎉 注册成功！欢迎开始学习~")
                auth_login(request, user)
                return redirect('student')
            else:
                # 老师需要管理员审核
                profile.is_approved = False
                profile.save()
                messages.info(
                    request,
                    "📋 注册成功！你的教师账号已提交审核，管理员审核通过后即可登录~"
                )
                return redirect('login')
    else:
        form = BootstrapUserCreationForm()
    return render(request, "registration/register.html", {"form": form})


def logout_view(request):
    """用户登出"""
    auth_logout(request)
    messages.info(request, "👋 已退出登录，下次再来玩哦~")
    return redirect("index")


# -------------------------- 数据接口视图 --------------------------
def list_courses(request):
    """课程列表（从 SQLite 读取，包含 Neo4j ID）"""
    courses = Course.objects.all().order_by('name')
    return JsonResponse({
        "courses": [{"id": c.neo4j_course_id, "name": c.name, "pk": c.id} for c in courses]
    })


def _course_video_list(course_id):
    """课程视频链接（内置 JSON + 课程级已采用推荐），仅返回链接不内嵌播放"""
    json_path = os.path.join(os.path.dirname(__file__), "course_videos.json")
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    videos = list(data.get(course_id, {}).get("videos", []))

    # 追加「已采用」的用户推荐视频（教师直接采用 / 学生审核通过后采用）
    if course_id:
        for rec in VideoRecommendation.objects.filter(course_id=course_id, status='approved'):
            videos.append({
                "p": "",
                "title": rec.title,
                "url": rec.url,
                "categories": [rec.category.strip() if rec.category.strip() else "推荐视频"],
                "recommended": True,
            })
    return videos


def course_videos(request):
    """课程视频链接（内置 JSON + 已采用的推荐视频，仅返回链接不内嵌播放）"""
    course_id = request.GET.get("course_id", "")
    return JsonResponse({"videos": _course_video_list(course_id)})


@login_required
def video_recommend_submit(request):
    """提交推荐视频链接（可绑定多个知识点；教师/管理员直接采用，学生进入待审核）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    course_id = request.POST.get("course_id", "").strip()
    # 支持多选：kp_ids 逗号分隔；兼容旧的单个 kp_id
    kp_ids_str = request.POST.get("kp_ids", "").strip() or request.POST.get("kp_id", "").strip()
    kp_ids = [x for x in (kp_ids_str or "").split(",") if x.strip()]
    title = request.POST.get("title", "").strip()
    url = request.POST.get("url", "").strip()
    if not course_id or not kp_ids or not title or not url:
        return JsonResponse({"error": "课程、知识点、标题、链接都不能为空"}, status=400)

    profile = request.user.userprofile

    # 只能为自己名下的课程推荐（教师：创建的/班级关联的；学生：所在班级关联的）
    if profile.role in ['teacher', 'admin']:
        allowed = (Course.objects.filter(teacher=request.user)
                   | Course.objects.filter(classrooms__teacher=request.user)
                   | Course.objects.filter(classrooms__members__student=request.user)).distinct()
    else:
        member_classrooms = ClassroomMember.objects.filter(student=request.user).values_list('classroom_id', flat=True)
        allowed = Course.objects.filter(classrooms__id__in=member_classrooms).distinct()
    if not allowed.filter(neo4j_course_id=course_id).exists():
        return JsonResponse({"error": "只能为你自己的课程推荐视频哦~"}, status=403)

    # 知识点名兜底：从课程知识点清单里按 ID 查
    kp_name_map = {k.get("id"): (k.get("name") or k.get("id")) for k in _get_course_kps(course_id)}

    is_teacher = profile.role in ['teacher', 'admin']
    norm_url = url.rstrip('/')
    remark = request.POST.get("remark", "").strip()

    created = 0
    skipped = 0
    for kp_id in kp_ids:
        # 去重：同一知识点下，相同链接若已存在「待审核 / 已采用」记录，则跳过该知识点
        # （被拒绝的链接允许再次推荐；比较时忽略首尾空格与末尾斜杠）
        dup = False
        for r in KpVideoRecommendation.objects.filter(kp_id=kp_id).exclude(status='rejected'):
            if r.url.strip().rstrip('/') == norm_url:
                dup = True
                break
        if dup:
            skipped += 1
            continue
        KpVideoRecommendation.objects.create(
            user=request.user,
            kp_id=kp_id,
            kp_name=kp_name_map.get(kp_id, kp_id)[:200],
            course_id=course_id,
            title=title[:200],
            url=url[:500],
            remark=remark,
            status='approved' if is_teacher else 'pending',
        )
        created += 1

    if created == 0 and skipped > 0:
        return JsonResponse({"error": "所选知识点的该视频链接都已被推荐过，无需重复推荐~"}, status=409)

    if created > 1:
        msg = f"✅ 已为 {created} 个知识点提交推荐" + ("（直接采用）" if is_teacher else "，等待教师审核~")
    else:
        msg = "✅ 已提交并直接采用" if is_teacher else "✅ 已提交，等待教师审核~"
    return JsonResponse({"ok": True, "created": created, "skipped": skipped, "msg": msg})


@login_required
def video_recommend_list(request):
    """我的推荐 + （教师/管理员）待审核列表 + 已采用列表（绑定知识点）"""
    profile = request.user.userprofile
    is_teacher = profile.role in ['teacher', 'admin']

    def _fmt(rec):
        return {
            "id": rec.id,
            "kp_id": rec.kp_id,
            "kp_name": rec.kp_name,
            "course_id": rec.course_id,
            "title": rec.title,
            "url": rec.url,
            "remark": rec.remark,
            "like_count": VideoLike.objects.filter(url=rec.url).count(),
            "status": rec.status,
            "status_display": rec.get_status_display(),
            "submitter": rec.user.username,
            "created_at": _format_dt(rec.created_at),
            "reviewed_by": rec.reviewed_by.username if rec.reviewed_by else "",
            "reviewed_at": _format_dt(rec.reviewed_at),
        }

    my = [_fmt(r) for r in KpVideoRecommendation.objects.filter(user=request.user)]
    pending = []
    approved = []
    if is_teacher:
        pending = [_fmt(r) for r in KpVideoRecommendation.objects.filter(status='pending')]
    else:
        approved = [_fmt(r) for r in KpVideoRecommendation.objects.filter(status='approved')]

    return JsonResponse({"my": my, "pending": pending, "approved": approved, "is_teacher": is_teacher})


@teacher_required
def video_recommend_review(request):
    """教师审核推荐视频：通过（采用）/ 拒绝"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        rec = KpVideoRecommendation.objects.get(id=request.POST.get("id", ""))
    except (KpVideoRecommendation.DoesNotExist, ValueError):
        return JsonResponse({"error": "推荐不存在"}, status=404)
    action = request.POST.get("action", "")
    if action == 'approve':
        rec.status = 'approved'
    elif action == 'reject':
        rec.status = 'rejected'
    else:
        return JsonResponse({"error": "无效操作"}, status=400)
    rec.reviewed_by = request.user
    rec.reviewed_at = timezone.now()
    rec.save()
    return JsonResponse({"ok": True, "status": rec.status, "msg": "已通过（采用）" if action == 'approve' else "已拒绝"})


@login_required
def bilibili_search(request):
    """B站素材检索（仅教师/管理员）：简易搜索，只返回标题/链接/封面，不下载、不落库。"""
    profile = request.user.userprofile
    if profile.role not in ['teacher', 'admin']:
        return JsonResponse({"error": "仅教师可检索素材"}, status=403)
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    keyword = (request.POST.get("keyword", "") or "").strip()
    if not keyword:
        return JsonResponse({"error": "请输入关键词"}, status=400)

    import urllib.request
    import urllib.parse

    # 单次、单页检索：仅由教师人工点击触发，不做循环 / 批量爬取
    query = urllib.parse.urlencode({
        "search_type": "video",
        "keyword": keyword,
        "page": 1,
        "page_size": 12,
        "order": "totalrank",
    })
    url = "https://api.bilibili.com/x/web-interface/search/type?" + query
    # 必须携带浏览器 User-Agent，避免被 B 站直接拒绝
    req = urllib.request.Request(url, headers={
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
        "Referer": "https://www.bilibili.com/",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })

    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = resp.read().decode("utf-8", "ignore")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("code") != 0:
            return JsonResponse({"ok": False, "error": "素材检索暂时不可用，请手动填写链接", "results": []})

        data_payload = data.get("data")
        result_list = data_payload.get("result") if isinstance(data_payload, dict) else None
        results = []
        for r in result_list or []:
            if not isinstance(r, dict):
                continue
            title = re.sub(r"<[^>]+>", "", str(r.get("title") or "")).strip()
            bvid = str(r.get("bvid") or "")
            link = str(r.get("arcurl") or "") or (("https://www.bilibili.com/video/" + bvid) if bvid else "")
            pic = str(r.get("pic") or "")
            if pic.startswith("//"):
                pic = "https:" + pic
            if not title or not link:
                continue
            results.append({"title": title, "url": link, "cover": pic})
            if len(results) >= 12:
                break
        return JsonResponse({"ok": True, "results": results})
    except Exception:
        # 捕获全部网络/解析异常，页面友好提示，绝不抛 500
        return JsonResponse({"ok": False, "error": "素材检索暂时不可用，请手动填写链接", "results": []})


# —— 知识点视频差异化匹配：按「知识点名 vs 视频标题」的相关度排序，避免同类知识点都返回同一批视频 ——
MAX_BUILTIN_VIDEOS = 8          # 每个知识点最多返回的内置视频条数
_ASCII_RE = re.compile(r'[A-Za-z][A-Za-z0-9./-]*')
_CN_RE = re.compile(r'[一-鿿]+')


def _strip_title_prefix(title):
    """去掉视频标题开头的章节编号，如 '4.4-c DRAM 刷新' -> 'DRAM 刷新'、'1-1' -> ''"""
    t = (title or '').strip()
    return re.sub(r'^[\d.]+(?:[-—][a-zA-Z0-9]*)?[\s:：]*', '', t).strip()


def _display_title(title):
    """展示用标题：去掉章节编号前缀；若去完为空则保留原标题（如数据库课程的 '1-1'）"""
    core = _strip_title_prefix(title)
    return core if core else (title or '').strip()


def _norm(s):
    """归一化：小写、去空白与常见标点（统一 ·/・ 等中点变体）"""
    s = (s or '').lower()
    return re.sub(r'[\s　·・．.、，,：:；;（）()【】\[\]\-—_/\\]+', '', s)


def _bigrams(norm_s):
    """中文二字词（bigram）集合，用于无分词库时的近似关键词重叠"""
    cn = ''.join(_CN_RE.findall(norm_s))
    return {cn[i:i + 2] for i in range(len(cn) - 1)}


def _title_relevance(kp_name, title):
    """知识点名与视频标题的相关度（越大越相关）：精确 > 包含 > 专有词/中文词重叠"""
    if not kp_name or not title:
        return 0
    name = _norm(kp_name)
    core = _norm(_strip_title_prefix(title))
    if not name or not core:
        return 0
    if name == core:
        return 100
    if name in core or core in name:
        return 60
    # ASCII 专有词（Cache/DRAM/CPU/PCIe/I/O 等）极具区分度
    a = {t.lower() for t in _ASCII_RE.findall(kp_name)}
    b = {t.lower() for t in _ASCII_RE.findall(title)}
    ascii_hit = len(a & b)
    # 中文 bigram 重叠
    bg = len(_bigrams(name) & _bigrams(core))
    return ascii_hit * 25 + bg * 6


@login_required
def kp_video_list(request):
    """检索弹窗「相关视频」：课程内置视频（按分类 + 名称相关度匹配）+ 社区推荐视频（按知识点），统一点赞"""
    kp_id = request.GET.get("kp_id", "").strip()
    course_id = request.GET.get("course_id", "").strip()
    cat = request.GET.get("cat", "").strip()
    kp_name = request.GET.get("kp_name", "").strip()
    sort = request.GET.get("sort", "time")  # time=内置按相关度+顺序，likes=按点赞数倒序

    videos = []

    # 1. 课程内置视频（course_videos.json + 课程级已采用推荐）：先按分类命中，
    #    再按「知识点名 vs 视频标题」相关度排序并截断，让不同知识点返回不同的重点视频
    if course_id and cat:
        norm_cat = cat.replace(" ", "")
        scored = []
        for v in _course_video_list(course_id):
            cats = [c.replace(" ", "") for c in (v.get("categories") or [])]
            if norm_cat not in cats:
                continue
            rel = _title_relevance(kp_name, v.get("title", ""))
            p = v.get("p") or 0
            scored.append((rel, p, v))
        scored.sort(key=lambda x: (-x[0], x[1]))
        for rel, p, v in scored[:MAX_BUILTIN_VIDEOS]:
            # 内置视频去掉章节编号前缀展示；用户推荐视频保留原题
            title = v.get("title", "")
            if not v.get("recommended"):
                title = _display_title(title)
            videos.append({
                "url": v.get("url", ""),
                "title": title,
                "p": p,
                "recommended": bool(v.get("recommended")),
                "submitter": "",
                "base_likes": v.get("base_likes", 0),
            })

    # 2. 社区推荐视频（绑定知识点，已审核通过）
    if kp_id:
        for rec in KpVideoRecommendation.objects.filter(kp_id=kp_id, status='approved').order_by('-created_at'):
            videos.append({
                "url": rec.url,
                "title": rec.title,
                "p": "",
                "recommended": True,
                "submitter": rec.user.username,
                "created_at": _format_dt(rec.created_at),
            })

    # 去重（按链接）
    seen, uniq = set(), []
    for v in videos:
        if v["url"] and v["url"] not in seen:
            seen.add(v["url"])
            uniq.append(v)

    # 点赞信息（内置与推荐统一按链接计数）
    urls = [v["url"] for v in uniq]
    liked_urls = set(VideoLike.objects.filter(user=request.user, url__in=urls).values_list("url", flat=True))
    like_counts = dict(
        VideoLike.objects.filter(url__in=urls).values("url").annotate(c=Count("id")).values_list("url", "c")
    )
    for v in uniq:
        # 展示点赞数 = 随机基础点赞数(base_likes) + 真实点赞数(VideoLike 表)
        v["like_count"] = like_counts.get(v["url"], 0) + (v.get("base_likes") or 0)
        v["liked"] = v["url"] in liked_urls

    # 排序：按点赞数时全局倒序；否则保持「内置在前、推荐在后」的构造顺序
    if sort == 'likes':
        uniq.sort(key=lambda v: (-v["like_count"], v["url"]))

    return JsonResponse({"videos": uniq})


@login_required
def kp_video_like(request):
    """视频点赞 / 取消点赞（内置与推荐视频统一按链接标识，同一用户对同一链接只能一次）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    url = request.POST.get("url", "").strip()
    if not url:
        return JsonResponse({"error": "缺少视频链接"}, status=400)

    like, created = VideoLike.objects.get_or_create(url=url, user=request.user)
    if created:
        liked = True
    else:
        like.delete()
        liked = False
    like_count = VideoLike.objects.filter(url=url).count()
    return JsonResponse({"ok": True, "liked": liked, "like_count": like_count})



def get_graph_data(request):
    """图谱 JSON 接口"""
    course_id = request.GET.get("course_id", "course_net002")
    try:
        with get_graph_db() as db:
            graph_data = db.get_course_graph(course_id)
        # 追加「根 → 分类 → 子主题 → 叶子」聚合层级（分层/3D 懒加载用）
        course = Course.objects.filter(neo4j_course_id=course_id).first()
        course_name = course.name if course else "知识图谱"
        graph_data["hierarchy"] = build_hierarchy(graph_data.get("nodes", []), course_name)
        return JsonResponse(graph_data, safe=False)
    except Exception as e:
        return JsonResponse({"error": f"数据库连接失败: {str(e)}"}, status=503)


def recommend_api(request):
    """学习路径推荐接口"""
    mastered_ids = request.GET.getlist("mastered_ids", [])
    if not mastered_ids:
        return JsonResponse({"recommend_list": []})
    try:
        with get_graph_db() as db:
            recommend_result = db.recommend_learning_path(mastered_ids)
        return JsonResponse({"recommend_list": recommend_result})
    except Exception as e:
        return JsonResponse({"error": f"推荐查询失败: {str(e)}"}, status=503)


# -------------------------- 教师端增删知识点接口 --------------------------
@teacher_required
def add_kp(request):
    """新增知识点"""
    if request.method == "POST":
        kp_id = request.POST.get("kp_id", "").strip()
        kp_name = request.POST.get("kp_name", "").strip()
        category = request.POST.get("category", "").strip()
        difficulty_str = request.POST.get("difficulty", "1").strip()
        content = request.POST.get("content", "").strip()

        if not all([kp_id, kp_name, category, content]):
            return JsonResponse({"msg": "请填写所有必填字段"}, status=400)
        try:
            difficulty = int(difficulty_str)
        except ValueError:
            return JsonResponse({"msg": "难度必须为数字"}, status=400)

        try:
            with get_graph_db() as db:
                with db.driver.session() as session:
                    course_id = request.POST.get("course_id", "course_net002").strip()
                    # 创建知识点节点并关联到课程
                    session.run(
                        """
                        MATCH (c:Course {course_id: $course_id})
                        CREATE (kp:KnowledgePoint {
                            kp_id: $id, kp_name: $name, category: $cat,
                            difficulty: $diff, content: $cont
                        })
                        CREATE (c)-[:CONTAINS]->(kp)
                        RETURN kp
                        """,
                        id=kp_id, name=kp_name, cat=category,
                        diff=difficulty, cont=content, course_id=course_id
                    )
            return JsonResponse({"msg": "🌸 知识点添加成功！"})
        except Exception as e:
            return JsonResponse({"msg": f"添加失败: {str(e)}"}, status=500)
    return JsonResponse({"msg": "仅支持 POST 请求"}, status=405)


@teacher_required
def del_kp(request):
    """删除知识点"""
    if request.method == "POST":
        kp_id = request.POST.get("kp_id", "").strip()
        if not kp_id:
            return JsonResponse({"msg": "请输入知识点编号"}, status=400)
        try:
            with get_graph_db() as db:
                with db.driver.session() as session:
                    session.run(
                        "MATCH (kp:KnowledgePoint {kp_id: $id}) DETACH DELETE kp",
                        id=kp_id
                    )
            return JsonResponse({"msg": "🗑️ 知识点删除成功！"})
        except Exception as e:
            return JsonResponse({"msg": f"删除失败: {str(e)}"}, status=500)
    return JsonResponse({"msg": "仅支持 POST 请求"}, status=405)


@teacher_required
def edit_kp(request):
    """编辑知识点"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST 请求"}, status=405)

    old_kp_id = request.POST.get("old_kp_id", "").strip()
    kp_id = request.POST.get("kp_id", "").strip()
    kp_name = request.POST.get("kp_name", "").strip()
    category = request.POST.get("category", "").strip()
    difficulty_str = request.POST.get("difficulty", "1").strip()
    content = request.POST.get("content", "").strip()

    if not all([old_kp_id, kp_id, kp_name, category, content]):
        return JsonResponse({"msg": "请填写所有必填字段"}, status=400)
    try:
        difficulty = int(difficulty_str)
    except ValueError:
        return JsonResponse({"msg": "难度必须为数字"}, status=400)

    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                # 更新节点属性，如果 id 变了则 set 新 id
                session.run(
                    """
                    MATCH (kp:KnowledgePoint {kp_id: $old_id})
                    SET kp.kp_id = $id, kp.kp_name = $name,
                        kp.category = $cat, kp.difficulty = $diff,
                        kp.content = $cont
                    """,
                    old_id=old_kp_id, id=kp_id, name=kp_name,
                    cat=category, diff=difficulty, cont=content
                )
        return JsonResponse({"msg": "🌸 知识点编辑成功！"})
    except Exception as e:
        return JsonResponse({"msg": f"编辑失败: {str(e)}"}, status=500)


# -------------------------- 文档上传解析接口 --------------------------
@teacher_required
def upload_doc(request):
    """上传并解析文档（PDF / TXT / DOCX）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST 请求"}, status=405)

    uploaded_file = request.FILES.get("file")
    if not uploaded_file:
        return JsonResponse({"error": "请选择要上传的文件"}, status=400)

    filename = uploaded_file.name.lower()

    if uploaded_file.size > 200 * 1024 * 1024:
        return JsonResponse({"error": "文件太大了，请上传小于 200MB 的文件~"}, status=400)

    # 优先用队友 AI 直接抽取（一条龙）
    from . import team_ai
    if team_ai.is_available():
        uploaded_file.seek(0)
        result = team_ai.extract_from_file(uploaded_file.read(), uploaded_file.name)
        if "error" not in result and result.get("knowledge_points"):
            # 队友返回了抽取结果，直接写入 Neo4j
            course_id = request.POST.get("course_id", "course_net002").strip()
            return _write_kps_to_neo4j(
                result["knowledge_points"],
                result.get("relations", []),
                course_id
            )
        # 队友返回空或失败，继续走解析+LLM抽取

    # 确保文件指针归零
    uploaded_file.seek(0)
    try:
        from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

        if filename.endswith(".txt"):
            text = _parse_txt(uploaded_file)
        elif filename.endswith(".pdf"):
            # 用线程池加超时，防止大 PDF 解析卡死（最多等 90 秒）
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_parse_pdf, uploaded_file)
                try:
                    text = future.result(timeout=90)
                except FuturesTimeoutError:
                    return JsonResponse({
                        "error": "PDF 解析超时（>90秒），文档可能过大或是扫描版。建议转为 TXT 格式再上传，或安装 Tesseract OCR 以支持图片型 PDF~"
                    }, status=400)
        elif filename.endswith(".docx"):
            text = _parse_docx(uploaded_file)
        else:
            return JsonResponse({"error": f"不支持的格式：{filename}，仅支持 PDF / TXT / DOCX~"}, status=400)

        if not text or not text.strip():
            # 最后兜底：尝试直接读取 raw bytes 搜索可见文本
            uploaded_file.seek(0)
            raw = uploaded_file.read()
            # 尝试从二进制中提取可见文本
            # 先试 UTF-8 全文解码
            text = raw.decode('utf-8', errors='replace')
            # 过滤掉乱码，保留中文+英文+数字+标点
            text = _re2.sub(r'[^一-鿿\w\s.,;:!?()（）、。，；：！？《》""''【】\-\+/]', ' ', text)
            text = _re2.sub(r'\s{2,}', '\n', text).strip()
            if not text or not text.strip():
                return JsonResponse({"error": "文档解析失败，可能是扫描版PDF。请尝试安装Tesseract OCR或将文档转为TXT格式再上传~"}, status=400)

        preview = text[:3000] if len(text) > 3000 else text
        kp_suggestions = _extract_kp_names(text)

        # 章节分割 + 段落清洗（供前端展示文档结构）
        from .text_process import clean_text, split_sections
        cleaned = clean_text(text)
        sections = [
            {"title": s["title"], "char_count": len(s["content"]), "preview": s["content"][:200]}
            for s in split_sections(cleaned)
        ]

        return JsonResponse({
            "msg": "解析成功！",
            "filename": uploaded_file.name,
            "text": text,
            "preview": preview,
            "char_count": len(text),
            "cleaned_char_count": len(cleaned),
            "section_count": len(sections),
            "kp_suggestions": kp_suggestions,
            "sections": sections,
        })

    except Exception as e:
        return JsonResponse({"error": f"解析失败: {str(e)}"}, status=500)


# -------------------------- AI 知识抽取接口 --------------------------
@teacher_required
def extract_kp(request):
    """AI 从解析文本中抽取知识点（单次截取，快速模式）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    text = request.POST.get("text", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not text or len(text) < 50:
        return JsonResponse({"error": "文本内容太少，至少需要50字才能抽取知识点~"}, status=400)

    # ========== 1. 优先调用队友 AI（快速路径） ==========
    from . import team_ai
    if team_ai.is_available():
        result = team_ai.extract_knowledge(text, course_id)
        if "error" not in result:
            kps = result.get("knowledge_points", [])
            relations = result.get("relations", [])
            if kps:
                return _extract_preview_response(kps, relations)
        # 队友失败，继续降级

    # ========== 2. 自研 LLM：单次截取（最快） ==========
    from .llm_client import llm_client
    from config.prompts import EXTRACT_PROMPT_TEMPLATE
    from .text_process import clean_text

    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM API Key 未配置，且队友AI不可用"}, status=503)

    # 清洗
    try:
        cleaned = clean_text(text)
        print(f"✅ 文本清洗完成，原始长度: {len(text)}，清洗后长度: {len(cleaned)}")
    except Exception as e:
        print(f"❌ 清洗失败: {e}")
        cleaned = text

    # ⭐ 关键：截取前 15000-20000 字符
    MAX_CHARS = 12000
    if len(cleaned) > MAX_CHARS:
        truncated = cleaned[:MAX_CHARS]
        last_punc = max(truncated.rfind('。'), truncated.rfind('！'), truncated.rfind('？'), truncated.rfind('\n'))
        if last_punc > MAX_CHARS * 0.7:
            truncated = truncated[:last_punc + 1]
        cleaned = truncated + "\n...（文档过长，截取核心部分）"
        print(f"✂️ 文本截断至 {len(cleaned)} 字符")

    # 检查 LLM 配置
    print(f"🔍 LLM 配置状态: api_key={'已配置' if llm_client.api_key else '未配置'}, model={llm_client.model}")

    # 构建 Prompt
    try:
        prompt = EXTRACT_PROMPT_TEMPLATE.replace("{text}", cleaned)
        print(f"📝 Prompt 构建完成，长度: {len(prompt)} 字符")
    except Exception as e:
        print(f"❌ Prompt 构建失败: {e}")
        return JsonResponse({"error": f"Prompt 构建失败: {str(e)}"}, status=500)

    # 调用 LLM
    try:
        print("🚀 正在调用 LLM...")
        result = llm_client.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=10000,
            timeout=60
        )
        print(f"✅ LLM 返回，内容长度: {len(result.get('content', '')) if 'error' not in result else 'error'}")
    except Exception as e:
        print(f"❌ LLM 调用异常: {e}")
        import traceback
        traceback.print_exc()
        return JsonResponse({"error": f"LLM 调用异常: {str(e)}"}, status=500)

    if "error" in result:
        print(f"❌ LLM 返回错误: {result['error']}")
        return JsonResponse({"error": f"LLM 调用失败: {result['error']}"}, status=500)

    raw = result["content"].strip()
    print(f"📄 LLM 原始返回前200字符: {raw[:200]}")

    # 清理 Markdown 包裹
    if raw.startswith("```json"):
        raw = raw[7:]
    elif raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    # 解析 JSON
    try:
        data = json.loads(raw)
        print(f"✅ JSON 解析成功，知识点数: {len(data.get('knowledge_points', []))}")
    except json.JSONDecodeError as e:
        print(f"❌ JSON 解析失败: {e}")
        print(f"📄 原始返回: {raw[:500]}")
        return JsonResponse({"error": f"AI 返回格式异常: {str(e)}"}, status=500)

    kps = data.get("knowledge_points", [])
    relations = data.get("relations", [])

    # 后处理：过滤和合并
    import hashlib
    filtered = []
    for kp in kps:
        name = kp.get("name", "").strip()
        content = kp.get("content", "").strip()
        if len(name) < 3 or len(content) < 10:
            continue
        if any(w in name or w in content for w in ["例子", "示例", "例如", "如下", "比如", "引言", "前言"]):
            continue
        if "kp_id" not in kp or not kp["kp_id"]:
            kp["kp_id"] = f"kp_{hashlib.md5(name.encode()).hexdigest()[:8]}"
        if "difficulty" not in kp or kp["difficulty"] not in [1, 2, 3]:
            kp["difficulty"] = 2
        filtered.append(kp)
        # 尝试修复截断的 JSON
    def fix_truncated_json(raw):
        """尝试补齐被截断的 JSON"""
        raw = raw.strip()
        if raw.endswith(','):
            raw = raw[:-1]
        if raw.count('{') > raw.count('}'):
            raw += '}'
        if raw.count('[') > raw.count(']'):
            raw += ']'
        if raw.count('"') % 2 != 0:
            raw += '"'
        return raw

    raw = result["content"].strip()
    raw = fix_truncated_json(raw)  # ⭐ 尝试修复

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"❌ JSON 解析失败: {e}")
        print(f"📄 原始返回: {raw[:500]}...")
        return JsonResponse({"error": f"AI 返回格式异常: {str(e)}"}, status=500)

    if not filtered:
        return JsonResponse({"error": "未识别到有效知识点"}, status=400)

    # 合并去重
    from extract_pipeline import merge_knowledge
    merged = merge_knowledge(filtered, relations, similarity_threshold=0.85)

    return _extract_preview_response(merged["knowledge_points"], merged["relations"])


def _extract_preview_response(kps, relations):
    """返回抽取预览（不写库），供教师在确认写入前删除/修改/新增。"""
    return JsonResponse({
        "msg": f"已提取 {len(kps)} 个知识点、{len(relations)} 条关系，请检查/编辑后确认写入",
        "knowledge_points": kps,
        "relations": relations,
        "preview": True,
    })


# 合法关系类型白名单（来自 LLM 的关系类型，需严格校验避免非法 Cypher 标签）
_RELATION_TYPES = {"PREREQUISITE", "RELATED_TO", "CONTAINS"}


def _write_kps_to_neo4j(kps, relations, course_id):
    """共用：将知识点和关系写入 Neo4j。

    含知识融合与消歧：
    - 批量内：按规范名（名称归一 + 同义别名）去重，同名/同义合并
    - 跨批次：写入前查找同名已有节点并复用其 kp_id，避免重复建点
    - 关系类型白名单校验，非法/缺失的类型跳过并计数
    """
    import os

    if not kps:
        return JsonResponse({"error": "未识别到知识点"}, status=400)

    from .text_process import canonical_kp_name

    # 1) 批量内融合：按规范名去重（内容更全的一条胜出）
    seen = {}
    merged = 0
    for kp in kps:
        if not isinstance(kp, dict):
            continue
        key = canonical_kp_name(kp.get("name", ""))
        if not key:
            key = f"__raw_{kp.get('kp_id', '')}_{id(kp)}"
        if key in seen:
            prev = seen[key]
            if len(str(kp.get("content", ""))) > len(str(prev.get("content", ""))):
                seen[key] = kp
            merged += 1
        else:
            seen[key] = kp
    unique_kps = list(seen.values())

    created = 0
    reused = 0
    written_rels = 0
    skipped_rels = 0
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                for kp in unique_kps:
                    name = str(kp.get("name", "")).strip()
                    name_key = canonical_kp_name(name)
                    kp_id = str(kp.get("kp_id", "")).strip()
                    if not kp_id:
                        kp_id = f"kp_{name_key or 'x'}_{os.urandom(3).hex()}"
                    diff = kp.get("difficulty", 1)
                    try:
                        diff = int(diff)
                    except (TypeError, ValueError):
                        diff = 1

                    # 融合：查找已存在的同名节点（规范名或原名），复用其 kp_id
                    try:
                        found = session.run(
                            "MATCH (kp:KnowledgePoint) "
                            "WHERE kp.name_key = $name_key OR kp.kp_name = $name "
                            "RETURN kp.kp_id AS kp_id LIMIT 1",
                            name_key=name_key, name=name,
                        ).single()
                    except Exception:
                        found = None
                    if found:
                        kp_id = found["kp_id"]
                        reused += 1

                    session.run(
                        "MERGE (kp:KnowledgePoint {kp_id: $id}) "
                        "SET kp.kp_name = $name, kp.name_key = $name_key, kp.category = $cat, "
                        "kp.difficulty = $diff, kp.content = $cont",
                        id=kp_id, name=name, name_key=name_key,
                        cat=str(kp.get("category", "")),
                        diff=diff, cont=str(kp.get("content", "")),
                    )
                    session.run(
                        "MATCH (c:Course {course_id: $cid}) "
                        "MATCH (kp:KnowledgePoint {kp_id: $kpid}) "
                        "MERGE (c)-[:CONTAINS]->(kp)",
                        cid=course_id, kpid=kp_id,
                    )
                    created += 1

                # 2) 关系写入（白名单校验）
                for rel in relations:
                    if not isinstance(rel, dict):
                        skipped_rels += 1
                        continue
                    rel_type = str(rel.get("type", "")).strip().upper()
                    from_id = str(rel.get("from", "")).strip()
                    to_id = str(rel.get("to", "")).strip()
                    if rel_type not in _RELATION_TYPES or not from_id or not to_id:
                        skipped_rels += 1
                        continue
                    try:
                        session.run(
                            "MATCH (a:KnowledgePoint {kp_id: $from_id}) "
                            "MATCH (b:KnowledgePoint {kp_id: $to_id}) "
                            f"MERGE (a)-[:{rel_type}]->(b)",
                            from_id=from_id, to_id=to_id,
                        )
                        written_rels += 1
                    except Exception:
                        skipped_rels += 1

    except Exception as e:
        return JsonResponse({"error": f"写入 Neo4j 失败: {str(e)}"}, status=500)

    return JsonResponse({
        "msg": f"成功写入 {created} 个知识点（融合合并 {merged} 个、复用 {reused} 个已有）、{written_rels} 条关系（跳过 {skipped_rels} 条非法）！",
        "knowledge_points": kps,
        "relations": relations,
        "merged_count": merged,
        "reused_count": reused,
        "written_relations": written_rels,
        "skipped_relations": skipped_rels,
    })


@teacher_required
def confirm_extract_kps(request):
    """确认写入：接收教师编辑后的知识点与关系，批量写入 Neo4j。"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    course_id = request.POST.get("course_id", "course_net002").strip()
    try:
        kps = json.loads(request.POST.get("knowledge_points", "[]"))
        relations = json.loads(request.POST.get("relations", "[]"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "知识点数据格式错误"}, status=400)

    if not isinstance(kps, list):
        return JsonResponse({"error": "知识点数据格式错误"}, status=400)
    # 过滤掉名称为空的知识点
    kps = [k for k in kps if isinstance(k, dict) and str(k.get("name", "")).strip()]
    if not kps:
        return JsonResponse({"error": "没有可写入的知识点（名称不能为空）"}, status=400)
    relations = [r for r in relations if isinstance(r, dict)] if isinstance(relations, list) else []

    return _write_kps_to_neo4j(kps, relations, course_id)


# -------------------------- 课程管理视图 --------------------------
import random
import string


@teacher_required
def create_course(request):
    """创建课程（SQLite + Neo4j 同步）"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    name = request.POST.get("name", "").strip()
    description = request.POST.get("description", "").strip()
    if not name:
        return JsonResponse({"msg": "请输入课程名称"}, status=400)

    # 生成唯一 neo4j_course_id
    base_id = 'course_' + name.lower().replace(' ', '_')[:20]
    neo4j_id = base_id
    counter = 1
    while Course.objects.filter(neo4j_course_id=neo4j_id).exists():
        neo4j_id = f"{base_id}_{counter}"
        counter += 1

    # 写入 SQLite
    course = Course.objects.create(
        name=name, teacher=request.user,
        description=description, neo4j_course_id=neo4j_id
    )

    # 同步写入 Neo4j
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                session.run(
                    "CREATE (c:Course {course_id: $id, course_name: $name, description: $desc})",
                    id=neo4j_id, name=name, desc=description
                )
    except Exception as e:
        return JsonResponse({"msg": f"课程已创建但 Neo4j 同步失败: {str(e)}"}, status=500)

    return JsonResponse({
        "msg": "课程创建成功！",
        "course": {"id": course.id, "name": course.name, "neo4j_id": neo4j_id}
    })


@login_required
def list_my_courses(request):
    """课程列表（教师看到自己创建的，学生看到班级关联的）"""
    profile = request.user.userprofile
    if profile.role in ['teacher', 'admin']:
        # 自己创建的 + 名下班级关联的 + 作为班级成员可访问的课程
        owned_courses = Course.objects.filter(teacher=request.user)
        class_courses = Course.objects.filter(
            classrooms__teacher=request.user
        )
        member_courses = Course.objects.filter(
            classrooms__members__student=request.user
        )
        courses = (owned_courses | class_courses | member_courses).distinct()
    else:
        # 学生通过班级关联的课程（M2M）
        member_classrooms = ClassroomMember.objects.filter(student=request.user).values_list('classroom_id', flat=True)
        courses = Course.objects.filter(classrooms__id__in=member_classrooms).distinct()

    return JsonResponse({
        "courses": [{
            "id": c.id, "name": c.name, "neo4j_id": c.neo4j_course_id,
            "description": c.description, "teacher": c.teacher.username,
            "created_at": c.created_at.strftime("%Y-%m-%d"),
        } for c in courses]
    })


@teacher_required
def delete_course(request, course_id):
    """删除课程"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    course = get_object_or_404(Course, id=course_id, teacher=request.user)

    neo4j_id = course.neo4j_course_id
    course.delete()  # SQLite 删除（班级的 course FK 自动设 null）

    # 同步删除 Neo4j 中的 Course 节点（保留知识点）
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                session.run(
                    "MATCH (c:Course {course_id: $id}) DETACH DELETE c",
                    id=neo4j_id
                )
    except Exception:
        pass

    return JsonResponse({"msg": f"课程「{course.name}」已删除"})


@teacher_required
def edit_course(request, course_id):
    """编辑课程名称/简介"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    course = get_object_or_404(Course, id=course_id, teacher=request.user)
    name = request.POST.get("name", "").strip()
    description = request.POST.get("description", "").strip()
    if not name:
        return JsonResponse({"msg": "课程名称不能为空"}, status=400)

    course.name = name
    course.description = description
    course.save()

    # 同步 Neo4j 节点名称/简介（保持 course_id 不变）
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                session.run(
                    "MATCH (c:Course {course_id: $id}) SET c.course_name = $name, c.description = $desc",
                    id=course.neo4j_course_id, name=name, desc=description
                )
    except Exception:
        pass

    return JsonResponse({"msg": "课程已更新！", "course": {"id": course.id, "name": course.name}})


# -------------------------- 班级管理视图 --------------------------

def _generate_class_code():
    """生成6位唯一班级代号（排除易混淆字符）"""
    chars = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
    for _ in range(100):
        code = ''.join(random.choices(chars, k=6))
        if not Classroom.objects.filter(code=code).exists():
            return code
    raise ValueError("无法生成唯一代号")


@teacher_required
def create_classroom(request):
    """创建班级"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    name = request.POST.get("name", "").strip()
    if not name:
        return JsonResponse({"msg": "请输入班级名称"}, status=400)
    try:
        code = _generate_class_code()
        room = Classroom.objects.create(name=name, code=code, teacher=request.user)
        return JsonResponse({
            "msg": "班级创建成功！",
            "id": room.id,
            "name": room.name,
            "code": room.code,
        })
    except Exception as e:
        return JsonResponse({"msg": f"创建失败: {str(e)}"}, status=500)


@login_required
def join_classroom(request):
    """加入班级（学生输入代号）"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    code = request.POST.get("code", "").strip().upper()
    if len(code) != 6:
        return JsonResponse({"msg": "请输入6位班级代号"}, status=400)

    room = get_object_or_404(Classroom, code=code)
    _, created = ClassroomMember.objects.get_or_create(
        classroom=room, student=request.user
    )
    if not created:
        return JsonResponse({"msg": f"你已经在「{room.name}」班级中了~"})
    return JsonResponse({
        "msg": f"成功加入「{room.name}」班级！",
        "classroom": {"id": room.id, "name": room.name, "code": room.code},
    })


@login_required
def my_classrooms(request):
    """我的班级列表"""
    profile = request.user.userprofile
    if profile.role in ['teacher', 'admin']:
        rooms = Classroom.objects.filter(teacher=request.user)
    else:
        rooms = Classroom.objects.filter(members__student=request.user)
    data = [{
        "id": r.id, "name": r.name, "code": r.code,
        "teacher": r.teacher.username, "count": r.member_count(),
        "course_ids": [c.neo4j_course_id for c in r.courses.all()],
        "course_names": [c.name for c in r.courses.all()],
        "created_at": r.created_at.strftime("%Y-%m-%d"),
    } for r in rooms]
    return JsonResponse({"classrooms": data})


@login_required
def class_detail(request, room_id):
    """班级详情 + 成员列表"""
    room = get_object_or_404(Classroom, id=room_id)
    members = room.members.select_related('student').all()
    return JsonResponse({
        "id": room.id, "name": room.name, "code": room.code,
        "teacher": room.teacher.username,
        "is_owner": request.user == room.teacher,
        "course_ids": [c.neo4j_course_id for c in room.courses.all()],
        "course_names": [c.name for c in room.courses.all()],
        "course_pks": [c.id for c in room.courses.all()],
        "members": [{
            "id": m.student.id,
            "username": m.student.username,
            "joined_at": m.joined_at.strftime("%Y-%m-%d %H:%M"),
        } for m in members],
    })


@teacher_required
def remove_member(request, room_id, user_id):
    """移除班级成员"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    room = get_object_or_404(Classroom, id=room_id)
    if room.teacher != request.user:
        return JsonResponse({"msg": "只有班主任才能移除成员"}, status=403)
    user = get_object_or_404(User, id=user_id)
    room.members.filter(student=user).delete()
    return JsonResponse({"msg": f"已将 {user.username} 移出班级"})


@teacher_required
def update_class_courses(request, room_id):
    """更新班级关联的课程"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    room = get_object_or_404(Classroom, id=room_id, teacher=request.user)
    course_ids = request.POST.getlist("course_ids", [])
    courses = Course.objects.filter(id__in=course_ids, teacher=request.user)
    room.courses.set(courses)
    names = [c.name for c in courses]
    return JsonResponse({"msg": "课程已更新！", "course_names": names})


@teacher_required
def rename_classroom(request, room_id):
    """重命名班级"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    room = get_object_or_404(Classroom, id=room_id, teacher=request.user)
    name = request.POST.get("name", "").strip()
    if not name:
        return JsonResponse({"msg": "班级名称不能为空"}, status=400)
    room.name = name
    room.save()
    return JsonResponse({"msg": "班级已重命名！", "name": room.name})


@teacher_required
def delete_classroom(request, room_id):
    """删除班级（级联删除成员/讨论/资料/任务）"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    room = get_object_or_404(Classroom, id=room_id, teacher=request.user)
    name = room.name
    room.delete()
    return JsonResponse({"msg": f"班级「{name}」已删除"})


# -------------------------- 班级空间视图 --------------------------
def _is_class_member(room, user):
    """检查用户是否是班级成员（老师或已加入的学生）"""
    return room.teacher == user or room.members.filter(student=user).exists()


def _is_teacher_user(user, room):
    """判断用户是否为老师身份（本班班主任，或 role 为 teacher/admin）"""
    if user == room.teacher:
        return True
    return getattr(getattr(user, 'userprofile', None), 'role', 'student') in ('teacher', 'admin')


@login_required
def class_space(request, room_id):
    """班级空间页面"""
    room = get_object_or_404(Classroom, id=room_id)
    if not _is_class_member(room, request.user):
        messages.error(request, "你不是这个班级的成员~")
        return redirect('student')

    posts_qs = room.posts.select_related('author__userprofile').all()[:50]
    posts = [{
        "author_name": p.author.username,
        "content": p.content,
        "time": p.created_at,
        "is_self": p.author_id == request.user.id,
        "is_teacher": _is_teacher_user(p.author, room),
    } for p in posts_qs]
    tasks = LearningTask.objects.filter(classroom_id=room_id).select_related('course', 'teacher').order_by('-created_at')[:20]
    is_teacher = room.teacher == request.user or request.user.userprofile.role == 'admin'
    if not is_teacher:
        tasks = tasks.filter(is_published=True)
    return render(request, "class_space.html", {
        "room": room,
        "posts": posts,
        "tasks": tasks,
        "is_teacher": is_teacher,
        "member_count": room.member_count(),
    })


@login_required
def create_post(request, room_id):
    """发帖"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    room = get_object_or_404(Classroom, id=room_id)
    if not _is_class_member(room, request.user):
        return JsonResponse({"msg": "你不是班级成员"}, status=403)

    content = request.POST.get("content", "").strip()
    if not content:
        return JsonResponse({"msg": "内容不能为空"}, status=400)

    post = ClassPost.objects.create(classroom=room, author=request.user, content=content)
    return JsonResponse({
        "msg": "发送成功",
        "post": {
            "id": post.id,
            "author": post.author.username,
            "content": post.content,
            "time": post.created_at.strftime("%m-%d %H:%M"),
            "is_teacher": _is_teacher_user(request.user, room),
        }
    })


@login_required
def class_posts(request, room_id):
    """讨论区帖子列表（JSON）"""
    room = get_object_or_404(Classroom, id=room_id)
    if not _is_class_member(room, request.user):
        return JsonResponse({"msg": "你不是班级成员"}, status=403)

    posts_qs = room.posts.select_related('author__userprofile').all()[:50]
    posts = [{
        "id": p.id,
        "author": p.author.username,
        "content": p.content,
        "time": p.created_at.strftime("%m-%d %H:%M"),
        "is_self": p.author_id == request.user.id,
        "is_teacher": _is_teacher_user(p.author, room),
    } for p in posts_qs]
    return JsonResponse({"posts": posts})


@login_required
def class_docs(request, room_id):
    """资料列表"""
    room = get_object_or_404(Classroom, id=room_id)
    if not _is_class_member(room, request.user):
        return JsonResponse({"msg": "你不是班级成员"}, status=403)

    docs = room.documents.select_related('uploaded_by').all()[:30]
    return JsonResponse({
        "documents": [{
            "id": d.id,
            "filename": d.filename,
            "uploaded_by": d.uploaded_by.username,
            "url": d.file.url,
            "time": d.uploaded_at.strftime("%Y-%m-%d %H:%M"),
        } for d in docs]
    })


@teacher_required
def upload_class_doc(request, room_id):
    """上传班级资料"""
    if request.method != "POST":
        return JsonResponse({"msg": "仅支持 POST"}, status=405)
    room = get_object_or_404(Classroom, id=room_id)
    if room.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"msg": "只有班主任能上传资料"}, status=403)

    uploaded_file = request.FILES.get("file")
    if not uploaded_file:
        return JsonResponse({"msg": "请选择文件"}, status=400)
    if uploaded_file.size > 200 * 1024 * 1024:
        return JsonResponse({"msg": "文件太大（最大200MB）"}, status=400)

    doc = ClassDocument.objects.create(
        classroom=room,
        uploaded_by=request.user,
        filename=uploaded_file.name,
        file=uploaded_file,
    )
    return JsonResponse({
        "msg": "上传成功！",
        "doc": {"id": doc.id, "filename": doc.filename, "url": doc.file.url}
    })


@login_required
def class_leaderboard(request, room_id):
    """班级学习排行榜（支持按练习次数/专注时长/经验等多维度排序）"""
    room = get_object_or_404(Classroom, id=room_id)
    if not _is_class_member(room, request.user):
        return JsonResponse({"error": "不是班级成员"}, status=403)

    course_ids = list(room.courses.values_list('neo4j_course_id', flat=True))
    members = room.members.select_related('student').all()
    rankings = []
    for m in members:
        user = m.student
        # 该学生在班级关联课程中的掌握数
        mastered = StudentMastery.objects.filter(user=user, course_id__in=course_ids).count()
        # 问答次数
        questions = ChatMessage.objects.filter(user=user, role='assistant').count()
        # 打卡天数
        checkins = DailyCheckIn.objects.filter(user=user).count()
        # 练习次数（任务提交）
        practices = TaskSubmission.objects.filter(student=user).count()
        # 累计经验（综合积分）
        points = mastered * 10 + questions * 2 + checkins * 3

        rankings.append({
            'username': user.username,
            'mastered': mastered,
            'questions': questions,
            'checkins': checkins,
            'practices': practices,
            'points': points,
        })

    # 默认按累计经验排序；前端可按维度重新排序
    rankings.sort(key=lambda x: x['points'], reverse=True)
    for i, r in enumerate(rankings):
        r['rank'] = i + 1

    return JsonResponse({'rankings': rankings})


# -------------------------- 学习任务 --------------------------
def _parse_deadline(value):
    """把前端 datetime-local 字符串解析为 timezone-aware 时间（解释为本地时区）"""
    if not value:
        return None
    value = str(value).strip()
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None
    if timezone.is_naive(dt):
        import zoneinfo
        try:
            tz = zoneinfo.ZoneInfo(settings.TIME_ZONE)
        except Exception:
            tz = timezone.get_current_timezone()
        dt = timezone.make_aware(dt, tz)
    return dt


def _parse_quiz_json(raw):
    """剥离 markdown 代码围栏，提取首个 JSON 数组"""
    import re
    if not raw:
        return None
    text = raw.strip()
    fence = re.search(r'```(?:json)?\s*(.*?)\s*```', text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start = text.find('[')
    end = text.rfind(']')
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        arr = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(arr, list):
        return None
    return arr


def _parse_grade_json(raw):
    """提取 AI 批改返回的 JSON 对象 {score, comment}"""
    import re
    if not raw:
        return None
    text = raw.strip()
    fence = re.search(r'```(?:json)?\s*(.*?)\s*```', text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start = text.find('{')
    end = text.rfind('}')
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def _norm_judge(v):
    s = str(v).strip()
    if s in ('对', '正确', '√', 'true', 'True', 'T', 'yes', '1', '是'):
        return True
    if s in ('错', '错误', '×', 'false', 'False', 'F', 'no', '0', '否'):
        return False
    return None


def _grade_objective(q, student_ans):
    """客观题判分：返回 (是否正确, 得分)。简答返回 (None, 0)。"""
    qtype = q.get('type', 'single')
    answer = q.get('answer')
    score = q.get('score') or 0
    try:
        score = float(score)
    except (TypeError, ValueError):
        score = 0
    if student_ans is None:
        student_ans = ''

    if qtype == 'single':
        correct = str(student_ans).strip().upper() == str(answer).strip().upper()
        return correct, score if correct else 0
    if qtype == 'multiple':
        def _norm_multi(v):
            if isinstance(v, list):
                return sorted(str(x).strip().upper() for x in v)
            return sorted(str(v).replace(' ', '').upper())
        correct = _norm_multi(student_ans) == _norm_multi(answer)
        return correct, score if correct else 0
    if qtype == 'judge':
        sa = _norm_judge(student_ans)
        ra = _norm_judge(answer)
        correct = (sa is not None and sa == ra)
        return correct, score if correct else 0
    if qtype == 'fill':
        def _norm_fill(v):
            return str(v).strip().lower().replace(' ', '').replace('\n', '')
        sa = _norm_fill(student_ans)
        accepted = str(answer).split('|') if answer else []
        accepted = [_norm_fill(a) for a in accepted if str(a).strip()]
        correct = sa in accepted
        return correct, score if correct else 0
    # short: 主观题，不自动判分
    return None, 0


def _compute_objective_score(task, answers):
    """计算客观题得分，返回 (得分, 是否含主观题)"""
    questions = _parse_quiz_json(task.questions_json) or []
    total = 0
    has_subjective = False
    for i, q in enumerate(questions):
        ok, pts = _grade_objective(q, answers.get(str(i)))
        if ok is None:
            has_subjective = True
            continue
        if ok:
            total += pts
    return total, has_subjective


def _save_wrong_question(user, course_id, kp_name, source, source_id, qtype, stem, options, answer, my_answer):
    """把一道错题写入错题本（按题干去重）。answer/my_answer 可为 str 或 list。"""
    import hashlib
    stem = (stem or '').strip()
    if not stem:
        return None
    options_json = ''
    if options:
        try:
            norm = []
            for o in options:
                if isinstance(o, dict):
                    norm.append({"key": o.get("key") or o.get("letter") or "", "text": o.get("text", "")})
            options_json = json.dumps(norm, ensure_ascii=False)
        except Exception:
            options_json = ''
    answer_str = json.dumps(answer, ensure_ascii=False) if isinstance(answer, (list, dict)) else str(answer)
    my_answer_str = json.dumps(my_answer, ensure_ascii=False) if isinstance(my_answer, (list, dict)) else str(my_answer)
    stem_hash = hashlib.md5(stem.encode('utf-8')).hexdigest()
    if WrongQuestion.objects.filter(user=user, source=source, source_id=source_id, stem_hash=stem_hash).exists():
        return None
    return WrongQuestion.objects.create(
        user=user, course_id=course_id, kp_name=kp_name or '', source=source,
        source_id=source_id, qtype=qtype or 'single', stem=stem,
        options_json=options_json, answer=answer_str, my_answer=my_answer_str,
        stem_hash=stem_hash,
    )


def _task_json(task, user, is_teacher):
    """序列化任务；学生端在未发布答案时隐藏标准答案"""
    include_answer = is_teacher or task.answer_published
    questions = _parse_quiz_json(task.questions_json) or []
    qs_display = []
    for q in questions:
        d = dict(q)
        if not include_answer:
            d.pop('answer', None)
        qs_display.append(d)
    return {
        "id": task.id,
        "classroom_id": task.classroom_id,
        "title": task.title,
        "task_type": task.task_type,
        "task_type_display": task.get_task_type_display(),
        "description": task.description,
        "course_id": task.course.neo4j_course_id,
        "course_name": task.course.name,
        "kp_ids": task.kp_ids,
        "deadline": _format_dt(task.deadline),
        "deadline_passed": bool(task.deadline and task.deadline < timezone.now()),
        "is_published": task.is_published,
        "published_at": _format_dt(task.published_at),
        "grading_mode": task.grading_mode,
        "answer_published": task.answer_published,
        "attachment": task.attachment.url if task.attachment else None,
        "attachment_name": task.attachment_name,
        "teacher": task.teacher.username,
        "created_at": _format_dt(task.created_at),
        "questions": qs_display,
        "question_count": len(questions),
    }


def _submission_json(sub):
    answers = json.loads(sub.answers_json) if sub.answers_json else {}
    return {
        "id": sub.id,
        "student": sub.student.username,
        "student_id": sub.student_id,
        "answers": answers,
        "attachment": sub.attachment.url if sub.attachment else None,
        "attachment_name": sub.attachment_name,
        "submitted_at": _format_dt(sub.submitted_at),
        "score": sub.score,
        "feedback": sub.feedback,
        "graded": sub.graded,
        "graded_by": sub.graded_by,
    }


@login_required
def task_create(request, room_id):
    """教师发布学习任务（支持测验/资料/作业、草稿、截止时间、附件）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        room = Classroom.objects.get(id=room_id, teacher=request.user)
    except Classroom.DoesNotExist:
        return JsonResponse({"error": "班级不存在或无权操作"}, status=403)

    title = request.POST.get("title", "").strip()
    course_id = request.POST.get("course_id", "")
    task_type = request.POST.get("task_type", "quiz")
    if task_type not in ('quiz', 'doc', 'homework'):
        task_type = 'quiz'
    description = request.POST.get("description", "").strip()
    grading_mode = request.POST.get("grading_mode", "ai")
    if grading_mode not in ('ai', 'manual'):
        grading_mode = 'ai'
    kp_ids = request.POST.get("kp_ids", "")
    questions_json = request.POST.get("questions_json", "").strip()
    is_published = request.POST.get("is_published", "") in ('1', 'true', 'True', 'on')

    if not title:
        return JsonResponse({"error": "请输入任务标题"}, status=400)
    if not course_id:
        return JsonResponse({"error": "请选择课程"}, status=400)

    course = Course.objects.filter(neo4j_course_id=course_id).first()
    if not course:
        return JsonResponse({"error": "课程不存在"}, status=400)
    # 允许教师使用自己创建或已关联到本班级的课程（不强制 teacher == request.user）
    if course.teacher != request.user and not room.courses.filter(id=course.id).exists():
        return JsonResponse({"error": "课程不存在或未关联到该班级"}, status=400)

    if task_type == 'quiz' and questions_json and _parse_quiz_json(questions_json) is None:
        return JsonResponse({"error": "试题数据格式错误"}, status=400)

    task = LearningTask(
        classroom=room, teacher=request.user, title=title, course=course,
        kp_ids=kp_ids, task_type=task_type, description=description,
        grading_mode=grading_mode, questions_json=questions_json,
        deadline=_parse_deadline(request.POST.get("deadline", "")),
        is_published=is_published,
    )
    if is_published:
        task.published_at = timezone.now()

    file = request.FILES.get("attachment")
    if file:
        if file.size > 200 * 1024 * 1024:
            return JsonResponse({"error": "附件太大（最大200MB）"}, status=400)
        task.attachment = file
        task.attachment_name = file.name
    task.save()
    return JsonResponse({"ok": True, "task": _task_json(task, request.user, True)})


@login_required
def task_detail(request, task_id):
    """任务详情 JSON"""
    task = get_object_or_404(LearningTask, id=task_id)
    if not _is_class_member(task.classroom, request.user):
        return JsonResponse({"error": "你不是该班级成员"}, status=403)
    is_teacher = task.classroom.teacher == request.user or request.user.userprofile.role == 'admin'
    return JsonResponse({"task": _task_json(task, request.user, is_teacher)})


@login_required
def task_edit(request, task_id):
    """教师编辑任务（可改内容并重新发布；不改发布状态时仅保存修改）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权操作"}, status=403)

    title = request.POST.get("title", "").strip()
    if not title:
        return JsonResponse({"error": "请输入任务标题"}, status=400)

    course_id = request.POST.get("course_id", "")
    task_type = request.POST.get("task_type", task.task_type)
    if task_type not in ('quiz', 'doc', 'homework'):
        task_type = task.task_type
    grading_mode = request.POST.get("grading_mode", task.grading_mode)
    if grading_mode not in ('ai', 'manual'):
        grading_mode = task.grading_mode
    questions_json = request.POST.get("questions_json", task.questions_json).strip()
    if task_type == 'quiz' and questions_json and _parse_quiz_json(questions_json) is None:
        return JsonResponse({"error": "试题数据格式错误"}, status=400)

    # 课程变更时校验权限（沿用 task_create 的规则）
    if course_id and course_id != task.course.neo4j_course_id:
        course = Course.objects.filter(neo4j_course_id=course_id).first()
        if not course:
            return JsonResponse({"error": "课程不存在"}, status=400)
        if course.teacher != request.user and not task.classroom.courses.filter(id=course.id).exists():
            return JsonResponse({"error": "课程不存在或未关联到该班级"}, status=400)
        task.course = course

    task.title = title
    task.task_type = task_type
    task.grading_mode = grading_mode
    task.description = request.POST.get("description", "").strip()
    task.kp_ids = request.POST.get("kp_ids", "")
    task.questions_json = questions_json
    task.deadline = _parse_deadline(request.POST.get("deadline", ""))

    # is_published=1 表示「保存并（重新）发布」；否则仅保存修改，保持原发布状态不变
    if request.POST.get("is_published", "") in ('1', 'true', 'True', 'on'):
        task.is_published = True
        task.published_at = timezone.now()

    file = request.FILES.get("attachment")
    if file:
        if file.size > 200 * 1024 * 1024:
            return JsonResponse({"error": "附件太大（最大200MB）"}, status=400)
        task.attachment = file
        task.attachment_name = file.name

    task.save()
    return JsonResponse({"ok": True, "task": _task_json(task, request.user, True)})


@login_required
def task_delete(request, task_id):
    """教师删除任务"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权操作"}, status=403)
    task.delete()
    return JsonResponse({"ok": True})


@login_required
def task_publish(request, task_id):
    """正式发布任务（学生可见）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权操作"}, status=403)
    task.is_published = True
    task.published_at = timezone.now()
    task.save()
    return JsonResponse({"ok": True, "task": _task_json(task, request.user, True)})


@login_required
def task_publish_answer(request, task_id):
    """发布答案（学生可见标准答案）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权操作"}, status=403)
    task.answer_published = True
    task.save()
    return JsonResponse({"ok": True, "task": _task_json(task, request.user, True)})


@teacher_required
def task_generate_quiz(request, room_id):
    """AI 生成多题型试题（供教师勾选发布）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    try:
        room = Classroom.objects.get(id=room_id, teacher=request.user)
    except Classroom.DoesNotExist:
        return JsonResponse({"error": "班级不存在或无权操作"}, status=403)

    course_id = request.POST.get("course_id", "")
    kp_ids = request.POST.get("kp_ids", "")
    types = request.POST.getlist("types") or [t for t in request.POST.get("types", "").split(",") if t]
    count = request.POST.get("count", "10")
    try:
        count = int(count)
    except ValueError:
        count = 10
    count = max(1, min(count, 30))

    ALLOWED = {'single', 'multiple', 'judge', 'fill', 'short'}
    types = [t.strip() for t in types if t.strip() in ALLOWED]
    if not types:
        types = ['single']

    kps = _get_course_kps(course_id)
    if kp_ids:
        selected = set(kp_ids.split(","))
        kps = [k for k in kps if k["id"] in selected]
    if not kps:
        return JsonResponse({"error": "未找到知识点，请先选择"}, status=400)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    from .llm_client import llm_client, build_quiz_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)
    messages = build_quiz_prompt(course_name, kps, types, count)
    result = llm_client.chat(messages, max_tokens=4000, timeout=180)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    questions = _parse_quiz_json(result["content"])
    if not questions:
        return JsonResponse({"result": result["content"], "parsed": False})
    return JsonResponse({"ok": True, "questions": questions})


@login_required
def task_submit(request, task_id):
    """学生提交作业/测验（客观题服务端判分）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if not _is_class_member(task.classroom, request.user):
        return JsonResponse({"error": "你不是该班级成员"}, status=403)
    if not task.is_published:
        return JsonResponse({"error": "任务未发布"}, status=400)
    if task.task_type == 'doc':
        return JsonResponse({"error": "资料任务无需提交"}, status=400)
    if task.deadline and timezone.now() > task.deadline:
        return JsonResponse({"error": "已超过截止时间，无法提交"}, status=400)

    answers_json = request.POST.get("answers_json", "")
    if answers_json:
        try:
            answers = json.loads(answers_json)
        except json.JSONDecodeError:
            return JsonResponse({"error": "答案数据格式错误"}, status=400)
    else:
        answers = {}

    sub, _ = TaskSubmission.objects.get_or_create(task=task, student=request.user)
    sub.answers_json = json.dumps(answers, ensure_ascii=False)
    file = request.FILES.get("attachment")
    if file:
        if file.size > 200 * 1024 * 1024:
            return JsonResponse({"error": "附件太大（最大200MB）"}, status=400)
        sub.attachment = file
        sub.attachment_name = file.name
    sub.submitted_at = timezone.now()

    questions = _parse_quiz_json(task.questions_json) or []
    if not questions:
        # 纯作业/无试题，等待老师批改
        sub.score = None
        sub.graded = False
        sub.graded_by = ''
        sub.feedback = ''
    else:
        objective, has_subjective = _compute_objective_score(task, answers)
        sub.score = objective
        sub.graded_by = 'auto'
        sub.graded = not has_subjective
        sub.feedback = "客观题已自动判分" if not has_subjective else "客观题已判分，主观题待批改"
        # 客观题答错的自动收集进错题本（主观题留待 AI/教师批改后处理）
        for i, q in enumerate(questions):
            ok, _pts = _grade_objective(q, answers.get(str(i)))
            if ok is False:
                _save_wrong_question(
                    user=request.user, course_id=task.course.neo4j_course_id,
                    kp_name=q.get('kp', ''), source='task', source_id=task.id,
                    qtype=q.get('type', 'single'), stem=q.get('stem', ''),
                    options=q.get('options'), answer=q.get('answer'),
                    my_answer=answers.get(str(i)),
                )
    sub.save()
    return JsonResponse({"ok": True, "submission": _submission_json(sub)})


@login_required
def task_submissions(request, task_id):
    """教师查看学生提交/答题情况"""
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权查看"}, status=403)
    subs = TaskSubmission.objects.filter(task=task).select_related('student')
    submitted = [_submission_json(s) for s in subs]
    submitted_ids = {s.student_id for s in subs}
    members = task.classroom.members.select_related('student').all()
    unsubmitted = [
        {"student": m.student.username, "student_id": m.student_id}
        for m in members if m.student_id not in submitted_ids
    ]
    return JsonResponse({
        "task": _task_json(task, request.user, True),
        "submitted": submitted,
        "unsubmitted": unsubmitted,
    })


@login_required
def task_my_submission(request, task_id):
    """学生查看自己的提交与得分"""
    task = get_object_or_404(LearningTask, id=task_id)
    if not _is_class_member(task.classroom, request.user):
        return JsonResponse({"error": "你不是该班级成员"}, status=403)
    sub = TaskSubmission.objects.filter(task=task, student=request.user).first()
    return JsonResponse({
        "task": _task_json(task, request.user, False),
        "submission": _submission_json(sub) if sub else None,
    })


@login_required
def task_grade_ai(request, task_id):
    """教师触发 AI 批改主观题"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权操作"}, status=403)
    student_id = request.POST.get("student_id", "")
    sub = TaskSubmission.objects.filter(task=task, student_id=student_id).first() if student_id else None
    if not sub:
        return JsonResponse({"error": "未找到该学生的提交"}, status=404)

    questions = _parse_quiz_json(task.questions_json) or []
    answers = json.loads(sub.answers_json) if sub.answers_json else {}
    objective, _ = _compute_objective_score(task, answers)

    from .llm_client import llm_client, build_grade_prompt
    subjective = 0
    comments = []
    has_short = False
    for i, q in enumerate(questions):
        if q.get('type') != 'short':
            continue
        has_short = True
        sa = answers.get(str(i), '')
        result = llm_client.chat(build_grade_prompt(q, sa, q.get('answer', '')), max_tokens=200, timeout=120)
        if 'error' in result:
            comments.append(f"第{i + 1}题：AI 批改失败")
            continue
        g = _parse_grade_json(result['content'])
        if g:
            pts = g.get('score') or 0
            try:
                pts = float(pts)
            except (TypeError, ValueError):
                pts = 0
            subjective += pts
            comments.append(f"第{i + 1}题（{pts}分）：{g.get('comment', '')}")
            # 主观题得分低于满分60%视为错题，收集进错题本
            full = q.get('score') or 10
            try:
                full = float(full)
            except (TypeError, ValueError):
                full = 10
            if full > 0 and pts < full * 0.6:
                _save_wrong_question(
                    user=sub.student, course_id=task.course.neo4j_course_id,
                    kp_name=q.get('kp', ''), source='task', source_id=task.id,
                    qtype='short', stem=q.get('stem', ''),
                    options=None, answer=q.get('answer', ''),
                    my_answer=sa,
                )

    if not has_short:
        sub.score = objective
        sub.graded = True
        sub.graded_by = 'auto'
        sub.feedback = "客观题自动判分"
    else:
        sub.score = objective + subjective
        sub.graded = True
        sub.graded_by = 'ai'
        sub.feedback = '\n'.join(comments) if comments else "AI 批改完成"
    sub.save()
    return JsonResponse({"ok": True, "submission": _submission_json(sub)})


@login_required
def task_grade_manual(request, task_id):
    """教师手动批改（打分 + 评语）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    task = get_object_or_404(LearningTask, id=task_id)
    if task.classroom.teacher != request.user and request.user.userprofile.role != 'admin':
        return JsonResponse({"error": "无权操作"}, status=403)
    student_id = request.POST.get("student_id", "")
    sub = TaskSubmission.objects.filter(task=task, student_id=student_id).first() if student_id else None
    if not sub:
        return JsonResponse({"error": "未找到该学生的提交"}, status=404)
    score = request.POST.get("score", "")
    feedback = request.POST.get("feedback", "").strip()
    if score == '':
        return JsonResponse({"error": "请输入分数"}, status=400)
    try:
        sub.score = float(score)
    except ValueError:
        return JsonResponse({"error": "分数格式错误"}, status=400)
    sub.feedback = feedback
    sub.graded = True
    sub.graded_by = 'teacher'
    sub.save()
    return JsonResponse({"ok": True, "submission": _submission_json(sub)})


@login_required
def task_detail_page(request, task_id):
    """任务详情页面（教师/学生共用）

    入口按「来源」区分：?mode=student 强制走学生做题界面（教师账号从学生端
    我的班级进入时也按学生看待）；其余（默认/教师端班级空间）按真实角色渲染。
    """
    task = get_object_or_404(LearningTask, id=task_id)
    if not _is_class_member(task.classroom, request.user):
        messages.error(request, "你不是该班级的成员~")
        return redirect('student')
    if request.GET.get('mode') == 'student':
        # 学生端入口：无论账号角色，一律按「做题」界面渲染
        is_teacher = False
    else:
        is_teacher = task.classroom.teacher == request.user or request.user.userprofile.role == 'admin'
    my_submission = None
    if not is_teacher:
        sub = TaskSubmission.objects.filter(task=task, student=request.user).first()
        if sub:
            my_submission = _submission_json(sub)
    return render(request, "task_detail.html", {
        "task": task,
        "room": task.classroom,
        "is_teacher": is_teacher,
        "task_json": json.dumps(_task_json(task, request.user, is_teacher), ensure_ascii=False),
        "my_submission_json": json.dumps(my_submission, ensure_ascii=False),
    })


@login_required
def task_list(request, room_id):
    """获取班级学习任务列表（含类型/状态/截止/提交数）；支持按标题、发布时间筛选"""
    try:
        Classroom.objects.get(id=room_id)
    except Classroom.DoesNotExist:
        return JsonResponse({"error": "班级不存在"}, status=404)

    tasks = LearningTask.objects.filter(classroom_id=room_id).select_related('course', 'teacher')

    # 筛选：标题关键词 + 发布时间区间（教师端历史任务查看用）
    q = request.GET.get("q", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    if q:
        tasks = tasks.filter(title__icontains=q)
    if date_from:
        tasks = tasks.filter(published_at__date__gte=date_from)
    if date_to:
        tasks = tasks.filter(published_at__date__lte=date_to)

    # 学生视角：附加本人提交状态，便于区分「待完成 / 已完成」
    my_subs = {s.task_id: s for s in TaskSubmission.objects.filter(task__classroom_id=room_id, student=request.user)}
    data = []
    for t in tasks:
        sub = my_subs.get(t.id)
        data.append({
            "id": t.id,
            "title": t.title,
            "task_type": t.task_type,
            "task_type_display": t.get_task_type_display(),
            "course_name": t.course.name,
            "course_id": t.course.neo4j_course_id,
            "kp_ids": t.kp_ids,
            "kp_count": t.kp_count,
            "teacher_name": t.teacher.username,
            "is_published": t.is_published,
            "answer_published": t.answer_published,
            "deadline": _format_dt(t.deadline),
            "deadline_passed": bool(t.deadline and t.deadline < timezone.now()),
            "created_at": _format_dt(t.created_at),
            "published_at": _format_dt(t.published_at),
            "submission_count": t.submissions.count(),
            "my_submitted": bool(sub),
            "my_score": sub.score if sub else None,
            "my_graded": bool(sub and sub.graded),
        })
    return JsonResponse({"tasks": data})


# -------------------------- 错题本 --------------------------
@login_required
def wrongbook_list(request):
    """错题本：按知识点分组返回当前用户的错题"""
    qs = WrongQuestion.objects.filter(user=request.user).order_by('-created_at')
    by_kp = {}
    for wq in qs:
        kp = wq.kp_name or '未分类'
        by_kp.setdefault(kp, []).append(wq)

    def _parse_val(v):
        try:
            return json.loads(v)
        except (json.JSONDecodeError, TypeError):
            return v

    def _serialize(wq):
        options = []
        if wq.options_json:
            try:
                options = json.loads(wq.options_json)
            except json.JSONDecodeError:
                options = []
        return {
            "id": wq.id,
            "course_id": wq.course_id,
            "kp_name": wq.kp_name,
            "source": wq.source,
            "source_display": dict(WrongQuestion.SOURCE_CHOICES).get(wq.source, ''),
            "source_id": wq.source_id,
            "qtype": wq.qtype,
            "stem": wq.stem,
            "options": options,
            "answer": _parse_val(wq.answer),
            "my_answer": _parse_val(wq.my_answer),
            "created_at": _format_dt(wq.created_at),
        }

    groups = [{"kp_name": kp, "questions": [_serialize(w) for w in by_kp[kp]]} for kp in by_kp]
    return JsonResponse({"groups": groups, "total": qs.count()})


@login_required
def wrongbook_remove(request):
    """移除错题（单题或批量）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    wid = request.POST.get("id", "")
    ids = request.POST.get("ids", "")
    try:
        if ids:
            id_list = [int(x) for x in ids.split(",") if x.strip()]
        elif wid:
            id_list = [int(wid)]
        else:
            return JsonResponse({"error": "缺少参数"}, status=400)
    except ValueError:
        return JsonResponse({"error": "参数错误"}, status=400)
    deleted = WrongQuestion.objects.filter(user=request.user, id__in=id_list).delete()[0]
    return JsonResponse({"ok": True, "deleted": deleted, "total": WrongQuestion.objects.filter(user=request.user).count()})


def _clean_kp_name(kp_name):
    """清洗错题本里的 kp_name：AI 生成时经常写成「名称: 描述」，
    这里只去掉描述部分和尾部标点（不切括号，因为「CPI（…）」这类括号是名称的一部分）。"""
    name = (kp_name or '').strip()
    if not name:
        return ''
    # 去掉「名称: 描述」里的描述部分
    for sep in ('：', ':'):
        if sep in name:
            head = name.split(sep, 1)[0].strip()
            if len(head) >= 2:
                name = head
                break
    # 去掉尾部标点
    name = name.rstrip('，,；;、')
    return name


def _match_kp(kps, kp_name):
    """在知识点清单里模糊查找 kp_name，返回匹配的知识点（找不到返回 None）。

    错题本里的 kp_name 可能不规范，与图谱标准名称不一致，这里做多级降级匹配，
    尽量取到真正的 content 作为出题依据，避免 AI 在无内容时瞎编或失败。
    """
    if not kp_name:
        return None
    name = kp_name.strip()
    by_name = {k.get("name"): k for k in kps if k.get("name")}

    # 0. 精确匹配
    if name in by_name:
        return by_name[name]

    # 1. 清洗后精确匹配
    cleaned = _clean_kp_name(name)
    if cleaned and cleaned != name and cleaned in by_name:
        return by_name[cleaned]

    # 2. 前缀 / 包含匹配（取名称最短的，避免误配到宽泛知识点）
    candidates = [
        k for k in kps if k.get("name") and (
            k["name"].startswith(cleaned) or cleaned.startswith(k["name"])
            or cleaned in k["name"] or k["name"] in cleaned
        )
    ]
    if candidates:
        candidates.sort(key=lambda k: len(k["name"]))
        return candidates[0]
    return None


@login_required
def wrongbook_practice(request):
    """根据某个知识点生成巩固练习题（错题本内「巩固练习」按钮）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    course_id = request.POST.get("course_id", "").strip()
    kp_name = request.POST.get("kp_name", "").strip()
    if not kp_name:
        return JsonResponse({"error": "缺少知识点"}, status=400)
    try:
        count = int(request.POST.get("count", "5"))
    except ValueError:
        count = 5
    count = max(1, min(count, 10))

    # 定位该知识点（取图谱里的 content 作为出题依据）
    kps = _get_course_kps(course_id) if course_id else []
    kp = _match_kp(kps, kp_name)
    if kp is None:
        # 仍取不到内容时，给 LLM 一个干净的名称兜底（去掉「: 描述」和残缺括号）
        kp = {"name": _clean_kp_name(kp_name) or kp_name, "content": ""}
    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else (course_id or "课程")

    from .llm_client import llm_client, build_quiz_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)
    messages = build_quiz_prompt(
        course_name, [kp], types=['single', 'multiple', 'judge', 'fill'], count=count)
    result = llm_client.chat(messages, max_tokens=4000, timeout=180)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    questions = _parse_quiz_json(result["content"])
    if not questions:
        # 偶发解析失败（模型多输出解释/围栏），追加一句强约束重试一次，提升成功率
        retry_msgs = messages + [{"role": "user", "content": "请只输出一个 JSON 数组，不要代码围栏、不要任何解释文字。"}]
        result = llm_client.chat(retry_msgs, max_tokens=4000, timeout=180)
        if "error" not in result:
            questions = _parse_quiz_json(result["content"])
    if not questions:
        return JsonResponse({"error": "生成失败，请重试", "raw": (result.get("content") or "")[:200]}, status=500)
    return JsonResponse({"ok": True, "kp_name": kp_name, "questions": questions})


# -------------------------- 智能问答视图 --------------------------
@login_required
def qa_ask(request):
    """智能问答：优先队友 AI，降级到 Neo4j 混合检索 + 本地 LLM"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not question:
        return JsonResponse({"error": "请输入问题"}, status=400)
    if len(question) > 500:
        return JsonResponse({"error": "问题太长啦，请控制在500字以内~"}, status=400)

    # ========== 1. 队友 AI 问答 ==========
    from . import team_ai
    if team_ai.is_available():
        result = team_ai.ask_question(question)
        if "error" not in result:
            answer = result.get("answer", "")
            refs = result.get("references") or []
            ChatMessage.objects.create(user=request.user, course_id=course_id, role='user', content=question)
            msg = ChatMessage.objects.create(
                user=request.user, course_id=course_id, role='assistant',
                content=answer, sources=json.dumps(refs[:5], ensure_ascii=False)
            )
            return JsonResponse({
                "answer": answer,
                "sources": refs[:5],
                "bot_msg_id": msg.id,
                "mode": "team_ai"
            })

    # ========== 2. Neo4j 检索（混合） + 本地 LLM ==========
    try:
        with get_graph_db() as db:
            context = rag_search_hybrid(question, course_id, db)
    except Exception as e:
        return JsonResponse({"error": f"知识检索失败: {str(e)}"}, status=503)

    from .llm_client import llm_client, build_rag_prompt
    messages = build_rag_prompt(question, context or [])

    raw_kps = [{"name": kp["name"], "content": kp["content"]} for kp in (context or [])[:5]]
    sources = [{"name": kp["name"], "content": kp["content"][:100]} for kp in (context or [])[:5]]

    answer = ""
    ai_error = None
    if llm_client.is_configured:
        result = llm_client.chat(messages)
        if "error" in result:
            ai_error = result["error"]
        else:
            answer = result["content"]

    if not answer:
        if raw_kps:
            parts = ["📚 **相关知识原文**\n"]
            for kp in raw_kps:
                parts.append(f"🔹 **{kp['name']}**\n{kp['content']}\n")
            if ai_error:
                parts.append(f"\n_（AI生成失败：{ai_error}）_")
            answer = "\n".join(parts)
        else:
            answer = f"抱歉，AI 暂时无法回答（{ai_error or '未配置API Key'}），请稍后再试~"

    ChatMessage.objects.create(user=request.user, course_id=course_id, role='user', content=question)
    msg = ChatMessage.objects.create(
        user=request.user, course_id=course_id, role='assistant',
        content=answer, sources=json.dumps(sources, ensure_ascii=False)
    )

    return JsonResponse({
        "answer": answer,
        "sources": sources,
        "bot_msg_id": msg.id,
        "mode": "local"
    })


@login_required
def qa_stream(request):
    """智能问答（流式）：Neo4j RAG + 本地 LLM 流式输出，思考过程用 reasoning_content 体现（deepseek-reasoner）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not question:
        return JsonResponse({"error": "请输入问题"}, status=400)
    if len(question) > 500:
        return JsonResponse({"error": "问题太长啦，请控制在500字以内~"}, status=400)

    # Neo4j RAG 检索（与 qa_ask 的本地 LLM 路径一致）
    try:
        with get_graph_db() as db:
            context = rag_search_hybrid(question, course_id, db)
    except Exception:
        context = []

    sources = [{"name": kp["name"], "content": kp["content"][:100]} for kp in (context or [])[:5]]
    raw_kps = [{"name": kp["name"], "content": kp["content"]} for kp in (context or [])[:5]]

    from .llm_client import llm_client, build_rag_prompt
    messages = build_rag_prompt(question, context or [])

    # 用户消息：在返回流式响应前保存，保证历史完整
    ChatMessage.objects.create(user=request.user, course_id=course_id, role='user', content=question)

    reasoning_model = getattr(settings, 'LLM_REASONING_MODEL', 'deepseek-reasoner')

    def _sse(event, payload):
        return f"event: {event}\ndata: {payload}\n\n"

    def event_stream():
        content_parts = []
        error_text = None
        finished = False
        try:
            for chunk in llm_client.chat_stream(messages, model=reasoning_model, max_tokens=8000):
                t = chunk.get("type")
                if t == "reasoning":
                    yield _sse("reasoning", json.dumps({"text": chunk["text"]}, ensure_ascii=False))
                elif t == "content":
                    content_parts.append(chunk["text"])
                    yield _sse("content", json.dumps({"text": chunk["text"]}, ensure_ascii=False))
                elif t == "error":
                    error_text = chunk["text"]
            finished = True
        except GeneratorExit:
            raise
        except Exception as e:
            error_text = f"流式输出中断: {str(e)}"

        answer = "".join(content_parts).strip()
        if not answer:
            # 回退：返回相关知识原文（附带 AI 失败原因）
            if raw_kps:
                parts = ["📚 **相关知识原文**\n"]
                for kp in raw_kps:
                    parts.append(f"🔹 **{kp['name']}**\n{kp['content']}\n")
                if error_text:
                    parts.append(f"\n_（AI生成失败：{error_text}）_")
                answer = "\n".join(parts)
            else:
                answer = f"抱歉，AI 暂时无法回答（{error_text or '未配置API Key'}），请稍后再试~"

        try:
            msg = ChatMessage.objects.create(
                user=request.user, course_id=course_id, role='assistant',
                content=answer, sources=json.dumps(sources, ensure_ascii=False)
            )
            bot_msg_id = msg.id
        except Exception:
            bot_msg_id = None

        if finished:
            # 流正常结束：若 LLM 无输出则把回退答案作为最后一个 content 事件下发
            if not content_parts:
                yield _sse("content", json.dumps({"text": answer}, ensure_ascii=False))
            yield _sse("done", json.dumps({
                "bot_msg_id": bot_msg_id,
                "sources": sources,
                "mode": "local"
            }, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


def _sse(event, payload):
    """构造一条 SSE 事件（event + data 两行，末尾空行分隔）。"""
    return f"event: {event}\ndata: {payload}\n\n"


def _stream_llm(messages, max_tokens=2000, temperature=0.7, model=None):
    """把 llm_client.chat_stream 的普通文本输出转成 (event, payload) 元组流。

    依次 yield ("content", {"text": 分片})，最后 yield ("done", {"text": 完整文本, "error": 错误或None})。
    供各流式视图在 StreamingHttpResponse 里消费：content 直接下发，done 处按需做后处理。
    """
    from .llm_client import llm_client
    parts = []
    error = None
    try:
        for chunk in llm_client.chat_stream(messages, temperature=temperature, max_tokens=max_tokens, model=model):
            t = chunk.get("type")
            if t == "content":
                parts.append(chunk["text"])
                yield ("content", {"text": chunk["text"]})
            elif t == "error":
                error = chunk["text"]
    except GeneratorExit:
        raise
    except Exception as e:
        error = str(e)
    yield ("done", {"text": "".join(parts).strip(), "error": error})


@login_required
def qa_lecture(request):
    """AI 老师语音讲解"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not question:
        return JsonResponse({"error": "请输入问题"}, status=400)

    # 检索相关知识
    try:
        with get_graph_db() as db:
            context = rag_search_hybrid(question, course_id, db)
    except Exception:
        context = []

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    from .llm_client import llm_client, build_lecture_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_lecture_prompt(question, course_name, context or [])
    result = llm_client.chat(messages, max_tokens=1000, timeout=60)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    return JsonResponse({"content": result["content"]})


@login_required
def qa_lecture_stream(request):
    """AI 老师语音讲解（流式输出）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not question:
        return JsonResponse({"error": "请输入问题"}, status=400)

    # 检索相关知识
    try:
        with get_graph_db() as db:
            context = rag_search_hybrid(question, course_id, db)
    except Exception:
        context = []

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    from .llm_client import llm_client, build_lecture_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_lecture_prompt(question, course_name, context or [])

    def event_stream():
        for ev, payload in _stream_llm(messages, max_tokens=1000):
            if ev == "content":
                yield _sse("content", json.dumps(payload, ensure_ascii=False))
            else:
                text = payload["text"]
                if not text:
                    text = f"抱歉，AI 老师暂时无法讲解（{payload['error'] or '未配置API Key'}）"
                    yield _sse("content", json.dumps({"text": text}, ensure_ascii=False))
                yield _sse("done", json.dumps({"text": text}, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@login_required
def qa_lecture_audio(request):
    """Edge-TTS 语音合成，返回 mp3 音频"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    text = request.POST.get("text", "").strip()
    if not text or len(text) < 10:
        return JsonResponse({"error": "文本太短"}, status=400)

    import asyncio, edge_tts, tempfile, os

    async def _generate():
        # 去掉制表符等语音读不出的字符
        clean = text.replace('\n', ' ').replace('\r', ' ')
        for ch in '┌┐└┘├┤│─┬┴┼╔╗╚╝║═→←↑↓●○◉◎►▸▪▹▸':
            clean = clean.replace(ch, '')
        communicate = edge_tts.Communicate(clean.strip(), 'zh-CN-XiaoxiaoNeural')
        tmp = tempfile.NamedTemporaryFile(suffix='.mp3', delete=False)
        tmp_path = tmp.name
        tmp.close()
        await communicate.save(tmp_path)
        return tmp_path

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        mp3_path = loop.run_until_complete(_generate())
        loop.close()
    except Exception as e:
        return JsonResponse({"error": f"语音合成失败: {str(e)}"}, status=500)

    response = FileResponse(open(mp3_path, 'rb'), content_type='audio/mpeg')
    response['Content-Disposition'] = 'inline; filename="lecture.mp3"'
    # 返回后清理临时文件
    import threading
    def cleanup():
        try:
            os.unlink(mp3_path)
        except OSError:
            pass
    threading.Timer(30, cleanup).start()
    return response


@login_required
def qa_history(request):
    """获取聊天历史"""
    course_id = request.GET.get("course_id", "course_net002")
    limit = int(request.GET.get("limit", 30))
    messages = ChatMessage.objects.filter(
        user=request.user, course_id=course_id
    ).order_by('-created_at')[:limit]

    return JsonResponse({
        "messages": [{
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "sources": json.loads(m.sources) if m.sources else [],
            "time": m.created_at.strftime("%m-%d %H:%M"),
        } for m in reversed(messages)]
    })


# -------------------------- 学习掌握度 --------------------------
@login_required
def toggle_mastery(request):
    """学生标记/取消掌握知识点"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    kp_id = request.POST.get("kp_id", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not kp_id:
        return JsonResponse({"error": "缺少知识点ID"}, status=400)

    try:
        mastery, created = StudentMastery.objects.get_or_create(
            user=request.user, course_id=course_id, kp_id=kp_id
        )
        if not created:
            # 已存在 → 取消掌握
            mastery.delete()
            return JsonResponse({"status": "unmastered", "kp_id": kp_id})
        return JsonResponse({"status": "mastered", "kp_id": kp_id})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@login_required
def get_my_mastery(request):
    """获取当前学生的掌握列表"""
    course_id = request.GET.get("course_id", "course_net002")
    ids = StudentMastery.objects.filter(
        user=request.user, course_id=course_id
    ).values_list('kp_id', flat=True)
    return JsonResponse({"mastered_ids": list(ids)})


@login_required
def study_master(request):
    """批改反馈后：按知识点名称一键标记为已掌握"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    kp_name = request.POST.get("kp_name", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not kp_name:
        return JsonResponse({"error": "缺少知识点名称"}, status=400)

    # 从 Neo4j 按名称解析知识点 ID（精确 → 包含 → 相似度兜底）
    import difflib
    kp_id = None
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                # 1. 精确匹配
                rec = session.run(
                    "MATCH (kp:KnowledgePoint) WHERE kp.kp_name = $name "
                    "RETURN kp.kp_id as id LIMIT 1",
                    name=kp_name
                ).single()
                if rec:
                    kp_id = rec["id"]
                else:
                    # 2. 包含匹配
                    rec = session.run(
                        "MATCH (kp:KnowledgePoint) "
                        "WHERE kp.kp_name CONTAINS $name OR $name CONTAINS kp.kp_name "
                        "RETURN kp.kp_id as id LIMIT 1",
                        name=kp_name
                    ).single()
                    if rec:
                        kp_id = rec["id"]
                    else:
                        # 3. 相似度兜底：名称整体最相似且超过阈值（避免误标到无关节点）
                        best_id, best_ratio = None, 0.0
                        for row in session.run(
                            "MATCH (kp:KnowledgePoint) RETURN kp.kp_id as id, kp.kp_name as nm"
                        ):
                            ratio = difflib.SequenceMatcher(None, kp_name, row["nm"]).ratio()
                            if ratio > best_ratio:
                                best_id, best_ratio = row["id"], ratio
                        if best_ratio >= 0.6:
                            kp_id = best_id
    except Exception:
        pass

    if not kp_id:
        return JsonResponse({"success": False, "error": f"未找到知识点「{kp_name}」"})

    StudentMastery.objects.get_or_create(
        user=request.user, course_id=course_id, kp_id=kp_id
    )
    return JsonResponse({"success": True, "kp_id": kp_id})


def _resolve_student_ids(classroom_id=""):
    """解析学情统计范围的学生ID列表。
    classroom_id 为空：所有已审核学生；否则：指定班级的学生。"""
    if classroom_id:
        return ClassroomMember.objects.filter(
            classroom_id=int(classroom_id)
        ).values_list('student_id', flat=True)
    return UserProfile.objects.filter(
        role='student', is_approved=True
    ).values_list('user_id', flat=True)


@teacher_required
def mastery_stats(request):
    """教师查看班级/课程的知识点掌握统计"""
    course_id = request.GET.get("course_id", "course_net002")
    classroom_id = request.GET.get("classroom_id", "").strip()

    # 统计范围：指定班级的学生，或所有已审核学生
    student_ids = _resolve_student_ids(classroom_id)

    total_students = len(set(student_ids))
    if total_students == 0:
        return JsonResponse({"stats": [], "total_students": 0})

    # 该课程下每个知识点的掌握人数
    from django.db.models import Count
    stats_qs = StudentMastery.objects.filter(
        course_id=course_id, user_id__in=student_ids
    ).values('kp_id').annotate(count=Count('id')).order_by('kp_id')

    stats = [{"kp_id": s["kp_id"], "count": s["count"],
              "rate": round(s["count"] / total_students * 100)} for s in stats_qs]

    # 从 Neo4j 批量获取 KP 名称
    try:
        kp_ids = [s["kp_id"] for s in stats]
        with get_graph_db() as db:
            with db.driver.session() as session:
                result = session.run(
                    "MATCH (kp:KnowledgePoint) WHERE kp.kp_id IN $ids RETURN kp.kp_id as kp_id, kp.kp_name as name",
                    ids=kp_ids
                )
                name_map = {r["kp_id"]: r["name"] for r in result}
        for s in stats:
            s["name"] = name_map.get(s["kp_id"], s["kp_id"])
    except Exception:
        for s in stats:
            s["name"] = s["kp_id"]

    return JsonResponse({"stats": stats, "total_students": total_students})


# -------------------------- 图谱AI智能研习 --------------------------
def _get_course_kps(course_id):
    """获取课程的知识点摘要"""
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                result = session.run(
                    "MATCH (c:Course {course_id: $cid})-[:CONTAINS*]->(kp:KnowledgePoint) "
                    "RETURN kp.kp_name as name, kp.content as content, kp.kp_id as id, "
                    "kp.category as category, kp.difficulty as difficulty",
                    cid=course_id
                )
                return [{"name": r["name"], "content": r["content"] or "", "id": r["id"],
                         "category": r["category"] or "其他", "difficulty": r["difficulty"] or 2} for r in result]
    except Exception:
        return []


def rag_search_hybrid(question, course_id, db):
    """混合检索：Neo4j 关键词为主；命中太少时用 LLM 语义兜底；最后叠加教材原文 BM25 检索。

    返回与 db.rag_search 相同格式：[{"name":..., "content":...}, ...]。
    关键词命中 >=3 时跳过 LLM 兜底（零额外开销）；教材原文片段始终叠加少量做语义增强。
    """
    import difflib
    results = []
    try:
        results = db.rag_search(question, course_id=course_id) or []
    except Exception:
        results = []

    # ---- LLM 语义兜底（关键词命中太少时）----
    if len(results) < 3:
        kps = _get_course_kps(course_id)
        name_list = [kp.get("name", "") for kp in kps if kp.get("name")]
        if name_list:
            from .llm_client import llm_client
            if llm_client.is_configured:
                # 控制清单长度，避免 prompt 过大拖慢兜底
                name_list = name_list[:80]
                prompt = (
                    "下面是某课程的知识点清单。请从中选出与问题最相关的知识点（最多 5 个）。"
                    "只输出知识点名称，每行一个，不要编号、不要解释、不要多余文字；没有相关的就输出「无」。\n\n"
                    f"问题：{question}\n\n知识点清单：\n" + "\n".join(f"- {n}" for n in name_list)
                )
                sel = llm_client.chat([{"role": "user", "content": prompt}], temperature=0.1, max_tokens=200, timeout=30)
                if "error" not in sel and sel.get("content"):
                    import re as _re
                    picked = []
                    for l in sel["content"].splitlines():
                        l = l.strip()
                        if not l:
                            continue
                        # 去掉可能的编号前缀「1. / 1、/ 1) / - / •」等
                        l = _re.sub(r'^[0-9０-９]+\s*[\.、．)）:：]\s*', '', l)
                        l = l.lstrip('-·•* \t').strip()
                        if l:
                            picked.append(l)
                    by_name = {kp.get("name"): kp for kp in kps if kp.get("name")}
                    existing = {r["name"] for r in results}
                    for p in picked:
                        if p == "无" or not p:
                            continue
                        if p in existing:
                            continue
                        kp = by_name.get(p)
                        if kp is None:
                            # 名称没对上 → 相似度兜底
                            best, best_r = None, 0.0
                            for n, k in by_name.items():
                                r = difflib.SequenceMatcher(None, p, n).ratio()
                                if r > best_r:
                                    best, best_r = k, r
                            kp = best if best_r >= 0.6 else None
                        if kp and kp["name"] not in existing:
                            results.append({"name": kp["name"], "content": kp.get("content", "")})
                            existing.add(kp["name"])
                        if len(results) >= 5:
                            break

    # ---- 教材原文 BM25 检索（关键词兜底）----
    try:
        from .textbook_retriever import bm25_retrieve
        for ch in bm25_retrieve(question, top_k=3):
            results.append({"name": "教材原文", "content": ch})
    except Exception:
        pass

    # ---- 向量检索（云端 embedding 语义召回，叠加增强）----
    try:
        from .vector_retriever import vector_search
        seen_names = {r.get("name") for r in results}
        seen_content = {r.get("content", "")[:40] for r in results}
        for it in vector_search(question, top_k=8):
            if it["type"] == "kp":
                if it["name"] in seen_names:
                    continue
                seen_names.add(it["name"])
                results.append({"name": it["name"], "content": it["content"]})
            else:
                key = it["content"][:40]
                if key in seen_content:
                    continue
                seen_content.add(key)
                results.append({"name": "教材原文", "content": it["content"]})
    except Exception:
        pass

    # 控制上下文总量，避免 prompt 过长
    return results[:10]


@login_required
def study_step1(request):
    """Step 1: 构建认知地图"""
    course_id = request.GET.get("course_id", "course_net002")
    kps = _get_course_kps(course_id)
    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    # 当前学生的掌握情况（用于个性化认知地图）
    mastered_ids = set(StudentMastery.objects.filter(
        user=request.user, course_id=course_id
    ).values_list('kp_id', flat=True))

    from .llm_client import llm_client, build_cognitive_map_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_cognitive_map_prompt(course_name, kps, mastered_ids)
    result = llm_client.chat(messages, max_tokens=2000)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)
    return JsonResponse({"result": result["content"]})


@login_required
def study_step1_stream(request):
    """Step 1: 构建认知地图（流式输出）"""
    course_id = request.GET.get("course_id", "course_net002")
    kps = _get_course_kps(course_id)
    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    # 当前学生的掌握情况（用于个性化认知地图）
    mastered_ids = set(StudentMastery.objects.filter(
        user=request.user, course_id=course_id
    ).values_list('kp_id', flat=True))
    weak_count = len([k for k in kps if k.get('id') not in mastered_ids])
    total_kps = len(kps)

    from .llm_client import llm_client, build_cognitive_map_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_cognitive_map_prompt(course_name, kps, mastered_ids)

    def event_stream():
        for ev, payload in _stream_llm(messages, max_tokens=2000):
            if ev == "content":
                yield _sse("content", json.dumps(payload, ensure_ascii=False))
            else:
                text = payload["text"]
                if not text:
                    text = f"抱歉，AI 生成认知地图失败（{payload['error'] or '未知错误'}）"
                    yield _sse("content", json.dumps({"text": text}, ensure_ascii=False))
                yield _sse("done", json.dumps({
                    "text": text,
                    "weak_count": weak_count,
                    "total": total_kps,
                }, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@login_required
def study_kp_explain_stream(request):
    """单个知识点「搜索解释」：RAG + 快模型流式输出（Markdown 文本/表格，不走语音）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not question:
        return JsonResponse({"error": "请输入问题"}, status=400)
    if len(question) > 500:
        return JsonResponse({"error": "问题太长啦"}, status=400)

    try:
        with get_graph_db() as db:
            context = rag_search_hybrid(question, course_id, db)
    except Exception:
        context = []

    sources = [{"name": kp["name"], "content": kp["content"][:100]} for kp in (context or [])[:5]]

    from .llm_client import llm_client, build_rag_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_rag_prompt(question, context or [])

    def event_stream():
        for ev, payload in _stream_llm(messages, max_tokens=2000):
            if ev == "content":
                yield _sse("content", json.dumps(payload, ensure_ascii=False))
            else:
                text = payload["text"]
                if not text:
                    text = f"抱歉，AI 暂时无法讲解（{payload['error'] or '未知错误'}）"
                    yield _sse("content", json.dumps({"text": text}, ensure_ascii=False))
                yield _sse("done", json.dumps({"text": text, "sources": sources}, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


def _load_course_video_index(course_id):
    """按「分类」构建视频索引：{规范化分类名: {title, url}}，供推荐路径里的视频链接用。"""
    import os
    json_path = os.path.join(os.path.dirname(__file__), "course_videos.json")
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    videos = list(data.get(course_id, {}).get("videos", []))

    # 追加「已采用」的用户推荐视频
    for rec in VideoRecommendation.objects.filter(course_id=course_id, status='approved'):
        videos.append({
            "title": rec.title,
            "url": rec.url,
            "categories": [rec.category.strip() if rec.category.strip() else "推荐视频"],
        })

    def _norm(s):
        return (s or "").replace(" ", "").replace("　", "").strip()

    index = {}
    for v in videos:
        title = v.get("title", "")
        url = v.get("url", "")
        if not url or not title:
            continue
        cats = v.get("categories") or []
        for c in cats:
            key = _norm(c)
            if key and key not in index:
                index[key] = {"title": title, "url": url}
    return index


@login_required
def study_learning_path_stream(request):
    """推荐学习路径：Markdown 流式输出，个性化（基于掌握度）+ 视频链接"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    user = request.user
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not course_id:
        return JsonResponse({"error": "缺少 course_id"}, status=400)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    kps = _get_course_kps(course_id)
    if not kps:
        return JsonResponse({"error": "课程无知识点"}, status=400)

    mastered_ids = set(StudentMastery.objects.filter(
        user=user, course_id=course_id
    ).values_list('kp_id', flat=True))

    video_index = _load_course_video_index(course_id)

    def _norm(s):
        return (s or "").replace(" ", "").replace("　", "").strip()

    mastery_data = []
    for kp in kps:
        raw_cat = (kp.get("category") or "").strip() or "其他"
        cat = _norm(kp.get("category", ""))
        vid = video_index.get(cat)
        mastery_data.append({
            "name": kp.get("name", ""),
            "id": kp.get("id", ""),
            "category": raw_cat,
            "difficulty": kp.get("difficulty", 2),
            "mastered": kp["id"] in mastered_ids,
            "video_title": vid["title"] if vid else "",
            "video_url": vid["url"] if vid else "",
        })

    from .llm_client import llm_client, build_learning_path_markdown_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_learning_path_markdown_prompt(course_name, mastery_data)

    def event_stream():
        for ev, payload in _stream_llm(messages, max_tokens=2500):
            if ev == "content":
                yield _sse("content", json.dumps(payload, ensure_ascii=False))
            else:
                text = payload["text"]
                if not text:
                    text = f"抱歉，AI 暂时无法生成学习路径（{payload['error'] or '未知错误'}）"
                    yield _sse("content", json.dumps({"text": text}, ensure_ascii=False))
                yield _sse("done", json.dumps({"text": text}, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


def _build_slides_from_json(slides, video_title, title_fallback, progress_cb):
    """正常处理 JSON 解析后的幻灯片"""
    import os
    from .image_gen import generate_image
    from .slide_render import render_slide

    if not slides:
        return _build_slides_from_llm("", title_fallback, progress_cb)
    
    total = len(slides)
    generated_slides = []
    gen_dir = os.path.join(settings.MEDIA_ROOT, 'generated')
    # 检查是否启用图片生成（默认 False）
    enable_image = getattr(settings, 'ENABLE_IMAGE_GENERATION', False)
    
    for i, slide in enumerate(slides):
        title = slide.get("slide_title", "") or slide.get("title", f"幻灯片 {i+1}")
        points = slide.get("points", []) or slide.get("bullet_points", [])
        narration = slide.get("narration", "") or slide.get("narration_text", "")
        image_prompt_user = slide.get("image_prompt", "")
        
        bg_path = None
        if enable_image:
            img_prompt = (
                f"Wide 16:9 educational illustration, absolutely no text, no letters, no numbers, no words. "
                f"Theme: {title}. "
                f"Composition: a clear visual of the topic on the right side, left side calm with open space. "
                f"{image_prompt_user} "
                f"Modern flat illustration, blue and teal palette."
            )[:800]
            img_result = generate_image(img_prompt, size="1280*720", n=1)
            bg_path = img_result.get("image_path") if img_result.get("ok") else None
        
        try:
            slide_path = render_slide(title, points, narration, bg_path=bg_path, out_dir=gen_dir)
            image_url = f"{settings.MEDIA_URL}generated/{os.path.basename(slide_path)}"
            image_ok = True
            image_error = ""
        except Exception as e:
            image_url = ""
            image_ok = False
            image_error = f"幻灯片渲染失败: {str(e)[:120]}"
        
        if bg_path and os.path.exists(bg_path):
            try:
                os.remove(bg_path)
            except OSError:
                pass
        
        generated_slides.append({
            "slide_num": i + 1,
            "title": title,
            "points": points,
            "narration": narration,
            "image_url": image_url,
            "image_ok": image_ok,
            "image_error": image_error,
        })
        
        if progress_cb:
            progress_cb(i + 1, total)
    
    return video_title, generated_slides

def _create_fallback_slides(raw_text, title_fallback):
    """从 LLM 返回的文本中提取内容，生成备用幻灯片（当 JSON 解析失败时使用）"""
    import re
    
    if not raw_text or len(raw_text.strip()) < 10:
        return [{
            "title": title_fallback,
            "points": ["📖 内容生成失败，请重新尝试"],
            "narration": "AI 未能生成有效内容，请重新生成。"
        }]
    
    lines = [l.strip() for l in raw_text.split('\n') if l.strip()]
    
    # 过滤掉干扰行
    filtered = []
    skip_starts = ['```', '---', '**', '好的', '以下', '这是', '请查收', '学弟学妹', '同学们']
    for line in lines:
        if len(line) < 3:
            continue
        if any(line.startswith(kw) for kw in skip_starts):
            continue
        if re.match(r'^[\d\s\.\-_]+$', line):
            continue
        filtered.append(line)
    
    if not filtered:
        return [{
            "title": title_fallback,
            "points": ["📖 未能提取到有效内容，请重新生成"],
            "narration": "内容提取失败，请重试。"
        }]
    
    # 尝试按幻灯片分组
    slides = []
    current_title = title_fallback
    current_points = []
    
    for line in filtered:
        if re.search(r'幻灯片\s*[\d一二三四五六七八九十]+', line) or re.search(r'第\s*[\d一二三四五六七八九十]+\s*页', line):
            if current_points:
                slides.append({
                    "title": current_title,
                    "points": current_points[:6],
                    "narration": "\n".join(current_points[:3]) if len(current_points) > 3 else "\n".join(current_points)
                })
                current_points = []
            current_title = line
        else:
            if re.match(r'^[🤔💡📖🧠✏️🎯✅⚠️💬📝🔑]', line) or re.match(r'^\d+[.、]', line):
                current_points.append(line)
            elif current_points:
                current_points[-1] = current_points[-1] + " " + line
            else:
                current_points.append(f"📌 {line}")
    
    if current_points:
        slides.append({
            "title": current_title,
            "points": current_points[:6],
            "narration": "\n".join(current_points[:3]) if len(current_points) > 3 else "\n".join(current_points)
        })
    
    if not slides:
        slides = [{
            "title": title_fallback,
            "points": [f"📖 {line[:60]}" for line in filtered[:6]],
            "narration": "\n".join(filtered[:8])
        }]
    
    return slides

def _build_slides_from_llm(raw, title_fallback, progress_cb=None):
    """从 LLM 返回的文本中提取 JSON，并生成幻灯片"""
    import os
    from .image_gen import generate_image
    from .slide_render import render_slide
    
    # 使用精准 JSON 提取器
    data = _extract_json_from_text(raw)
    
    if data:
        slides = data.get("slides", [])
        video_title = data.get("title", title_fallback)
        if slides:
            # 如果 JSON 解析成功，直接渲染（如有图片生成则调用）
            return _build_slides_from_json(slides, video_title, title_fallback, progress_cb)
    
    # 如果提取失败，打印详细日志帮助调试
    print("⚠️ JSON 提取失败，原始内容前500字符:")
    print(raw[:500])
    
    # Fallback：从原始文本中提取内容
    fallback_slides = _create_fallback_slides(raw, title_fallback)
    video_title = title_fallback
    generated_slides = _render_fallback_slides(fallback_slides, title_fallback, progress_cb)
    return video_title, generated_slides

def _extract_json_from_text(text):
    """从文本中精准提取 JSON 对象，处理各种前缀/后缀干扰"""
    import re
    import json
    
    text = text.strip()
    
    # 1. 清理 Markdown 代码块
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    
    # 2. 找到第一个 { 或 [
    start = -1
    for i, ch in enumerate(text):
        if ch in '{[':
            start = i
            break
    
    if start == -1:
        return None
    
    # 3. 使用栈匹配找到完整的 JSON 结尾
    stack = []
    in_string = False
    escape = False
    end = -1
    
    for i in range(start, len(text)):
        ch = text[i]
        if escape:
            escape = False
            continue
        if ch == '\\':
            escape = True
            continue
        if ch == '"' and not escape:
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in '{[':
            stack.append(ch)
        elif ch == '}' and stack and stack[-1] == '{':
            stack.pop()
            if not stack:
                end = i + 1
                break
        elif ch == ']' and stack and stack[-1] == '[':
            stack.pop()
            if not stack:
                end = i + 1
                break
    
    if end == -1:
        return None
    
    json_str = text[start:end]
    
    # 4. 尝试解析
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        # 尝试修复常见问题：尾随逗号
        json_str = re.sub(r',\s*}', '}', json_str)
        json_str = re.sub(r',\s*]', ']', json_str)
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            return None

def _render_fallback_slides(fallback_slides, title_fallback, progress_cb):
    """渲染备用幻灯片（不调用 AI 图片生成）"""
    import os
    from .slide_render import render_slide
    
    generated_slides = []
    total = len(fallback_slides)
    gen_dir = os.path.join(settings.MEDIA_ROOT, 'generated')
    
    for i, slide in enumerate(fallback_slides):
        title = slide.get("title", f"幻灯片 {i+1}")
        points = slide.get("points", [])
        narration = slide.get("narration", "")
        
        try:
            slide_path = render_slide(title, points, narration, bg_path=None, out_dir=gen_dir)
            image_url = f"{settings.MEDIA_URL}generated/{os.path.basename(slide_path)}"
            image_ok = True
            image_error = ""
        except Exception as e:
            image_url = ""
            image_ok = False
            image_error = f"幻灯片渲染失败: {str(e)[:120]}"
        
        generated_slides.append({
            "slide_num": i + 1,
            "title": title,
            "points": points,
            "narration": narration,
            "image_url": image_url,
            "image_ok": image_ok,
            "image_error": image_error,
        })
        
        if progress_cb:
            progress_cb(i + 1, total)
    
    return generated_slides




def _run_video_generation(video_id, messages, title_fallback):
    """后台线程入口：LLM → 解析+图片 → 写库；异常写 status='error'。"""
    from .llm_client import llm_client

    def _set_progress(done, total):
        GeneratedVideo.objects.filter(id=video_id).update(progress=f"{done}/{total}")

    try:
        result = llm_client.chat(messages, temperature=0.6, max_tokens=8000, timeout=120)
        
        # ========== 添加诊断日志 ==========
        print("=" * 60)
        print(f"🔍 视频生成诊断: video_id={video_id}")
        print(f"🔍 result keys: {result.keys()}")
        if "error" in result:
            print(f"❌ LLM 返回错误: {result['error']}")
            raise RuntimeError(result["error"])
        
        content = result.get("content", "")
        print(f"🔍 content 长度: {len(content)}")
        print(f"🔍 content 前500字符: {content[:500]}")
        print("=" * 60)
        
        if not content or len(content.strip()) < 50:
            raise RuntimeError(f"LLM 返回内容为空或太短 (长度: {len(content)})")
            
        title, slides = _build_slides_from_llm(result["content"], title_fallback, progress_cb=_set_progress)
        v = GeneratedVideo.objects.get(id=video_id)
        v.title = title or title_fallback
        v.slides_json = json.dumps(slides, ensure_ascii=False)
        v.status = 'done'
        v.progress = f"{len(slides)}/{len(slides)}"
        v.save(update_fields=['title', 'slides_json', 'status', 'progress'])
    except Exception as e:
        error_msg = str(e)[:500]
        GeneratedVideo.objects.filter(id=video_id).update(status='error', error=error_msg)
        print(f"❌ 视频生成失败: {error_msg}")
        import traceback
        traceback.print_exc()
    finally:
        from django.db import connection
        connection.close()


@login_required
def study_video_slides(request):
    """Step 2: 生成教学视频 — PPT幻灯片图片+讲解文本"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    course_id = request.POST.get("course_id", "course_net002").strip()
    kp_ids_str = request.POST.get("kp_ids", "").strip()
    if not kp_ids_str:
        return JsonResponse({"error": "请选择知识点"}, status=400)

    selected_ids = set(kp_ids_str.split(","))
    all_kps = _get_course_kps(course_id)
    selected_kps = [kp for kp in all_kps if kp["id"] in selected_ids]
    if not selected_kps:
        return JsonResponse({"error": "未找到选中知识点"}, status=400)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    from .llm_client import llm_client, build_video_slides_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    slide_count = min(max(len(selected_kps) // 2 + 1, 3), 6)
    messages = build_video_slides_prompt(course_name, selected_kps, slide_count=slide_count)

    import threading
    # ★★★ 保存 kp_ids 到 extra_json ★★★
    video = GeneratedVideo.objects.create(
    user=request.user, kind='student', course_id=course_id,
    title='生成中...', status='generating', progress='0/0',
    extra_json=json.dumps({"kp_ids": kp_ids_str})   # ← 新增
)
    # 每个账号最多保留 10 个生成视频，超出自动删除最旧的
    _enforce_generated_video_limit(request.user)
    threading.Thread(target=_run_video_generation,
                     args=(video.id, messages, course_name), daemon=True).start()
    return JsonResponse({"ok": True, "video_id": video.id})


@login_required
def study_slide_audio(request):
    """单页幻灯片语音合成（Edge-TTS）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    text = request.POST.get("text", "").strip()
    if not text or len(text) < 10:
        return JsonResponse({"error": "文本太短"}, status=400)

    import asyncio, edge_tts, tempfile

    async def _generate():
        clean = text.replace('\n', ' ').replace('\r', ' ')
        for ch in '┌┐└┘├┤│─┬┴┼╔╗╚╝║═→←↑↓●○◉◎►▸▪▹▸':
            clean = clean.replace(ch, '')
        communicate = edge_tts.Communicate(clean.strip(), 'zh-CN-XiaoxiaoNeural')
        tmp = tempfile.NamedTemporaryFile(suffix='.mp3', delete=False)
        tmp_path = tmp.name
        tmp.close()
        await communicate.save(tmp_path)
        return tmp_path

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        mp3_path = loop.run_until_complete(_generate())
        loop.close()
    except Exception as e:
        return JsonResponse({"error": f"语音合成失败: {str(e)}"}, status=500)

    response = FileResponse(open(mp3_path, 'rb'), content_type='audio/mpeg')
    response['Content-Disposition'] = 'inline; filename="slide_audio.mp3"'
    import threading
    def cleanup():
        try:
            os.unlink(mp3_path)
        except OSError:
            pass
    threading.Timer(30, cleanup).start()
    return response


@login_required
def study_kps(request):
    """获取课程知识点列表（供前端选择）"""
    course_id = request.GET.get("course_id", "")
    if not course_id:
        return JsonResponse({"error": "缺少 course_id"}, status=400)
    kps = _get_course_kps(course_id)
    # 按分类分组
    categories = {}
    for kp in kps:
        cat = kp.get("category", "其他")
        if cat not in categories:
            categories[cat] = []
        categories[cat].append({"id": kp["id"], "name": kp["name"]})
    return JsonResponse({"kps": kps, "categories": categories, "total": len(kps)})


@login_required
def study_step3(request):
    """Step 3: 深度自测 — 返回结构化题目数据"""
    course_id = request.GET.get("course_id", "course_net002")
    kp_ids = request.GET.get("kp_ids", "")  # 逗号分隔的可选 kp_id 列表
    kps = _get_course_kps(course_id)

    # 如果指定了知识点，只保留选中的
    if kp_ids:
        selected = set(kp_ids.split(","))
        kps = [kp for kp in kps if kp["id"] in selected]

    if not kps:
        return JsonResponse({"error": "未找到知识点，请先选择"}, status=400)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    from .llm_client import llm_client, build_test_prompt
    messages = build_test_prompt(course_name, kps)
    result = llm_client.chat(messages, max_tokens=2500)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    raw = result["content"]
    # 记录本次测试考察的知识点标准名称，供 step4 反馈时让 AI 逐字引用（否则 AI 会自造描述性名称，导致一键标记匹配不到节点）
    request.session['test_kp_names'] = [kp.get("name", "") for kp in kps if kp.get("name")]
    questions_data = _parse_test_output(raw)
    if not questions_data:
        return JsonResponse({"result": raw, "parsed": False})

    return JsonResponse({"result": raw, "parsed": True, "questions": questions_data})


def _parse_test_output(text):
    """解析 LLM 输出的试题文本 → 结构化数据（宽松模式）"""
    import re as _re
    text = text.replace('**', '').replace('### ', '').replace('\r', '')
    # 去掉常见的 LLM 开场白行
    text = _re.sub(r'^(好的|以下是|以下为|这是).*?\n', '', text)
    lines = text.split('\n')

    questions = []
    current = None
    desc_lines = []
    seen_nums = set()

    for line in lines:
        t = line.strip()
        if not t or t == '---':
            continue
        # 跳过答案行
        if '【答案' in t or _re.match(r'^答案[：:]', t):
            continue
        # 跳过明显的分隔标题（如"第一部分"）
        if _re.match(r'^[#第].*[部分块]', t):
            continue

        # 新题目：匹配 "第X题" 或 "X." 或 "X、" 等序号格式
        qm = _re.search(r'第\s*(\d+)\s*题', t) or _re.match(r'^(\d+)\s*[\.、．)）]', t)
        if qm:
            num = int(qm.group(1))
            if num not in seen_nums:  # 避免重复
                if current:
                    current['description'] = '\n'.join(desc_lines).strip()
                    questions.append(current)
                    desc_lines = []
                seen_nums.add(num)
                # 提取「考察知识点」并剥离括号，让标题更干净（供错题本分类）
                kp = ''
                kp_m = _re.search(r'[（(]考察知识点[：:]\s*([^）)]+)[）)]', t)
                if kp_m:
                    # AI 有时写成「名称: 描述」，清洗成纯名称，便于错题本分类和巩固练习匹配
                    kp = _clean_kp_name(kp_m.group(1).strip()) or kp_m.group(1).strip()
                title_clean = _re.sub(r'[（(]考察知识点[：:][^）)]*[）)]\s*', '', t).strip()
                current = {'num': num, 'title': title_clean, 'kp': kp, 'options': [], 'description': ''}
                continue

        # 选项：A. B. C. D. 或 A) B) 等
        om = _re.search(r'^([A-Da-d])\s*[\.、．）\)]', t)
        if om and current:
            current['options'].append({'letter': om.group(1).upper(), 'text': t})
            continue

        # 题目描述（选项之前的内容）
        if current and not current['options']:
            desc_lines.append(t)

    if current:
        current['description'] = '\n'.join(desc_lines).strip()
        questions.append(current)

    # 按题号排序
    questions.sort(key=lambda q: q['num'])
    # 重新编号
    for i, q in enumerate(questions):
        q['num'] = i + 1

    return [q for q in questions if q['options']] or None  # 只要至少有选项的题


def _parse_feedback_kps(feedback_text):
    """对 step4 报告做后处理：去掉收尾段，并提取「推荐掌握 / 薄弱」知识点名。"""
    import re
    # 去掉 AI 有时额外追加的收尾段（"最后的话/送你一句话/最后，请记住" + 署名 + 日期）
    _m = re.search(r'\n\s*---+\s*\n+\s*(?:🌱\s*)?\*{0,3}\s*(?:最后|——\s*你的课程)', feedback_text)
    if _m:
        feedback_text = feedback_text[:_m.start()].rstrip()

    # 提取「推荐标记为已掌握」知识点
    recommended_kps = []
    rec_match = re.search(
        r'#{2,}\s*✅\s*推荐标记为已掌握[^\n]*\n+(.*?)(?=\n#{2,}\s|\Z)',
        feedback_text, re.DOTALL
    )
    if rec_match:
        rec_body = rec_match.group(1)
        for line in rec_body.strip().split('\n'):
            raw = line.strip()
            # 过滤掉非 KP 行：空行、分隔线、表格行、标题行、引用/提示语
            if not raw or len(raw) <= 1:
                continue
            if raw.startswith('#') or raw.startswith('|') or raw.startswith('>'):
                continue
            if raw.startswith('---') or raw.startswith('==='):
                continue
            kp = raw.lstrip('-•·>* ').strip()
            if not kp or len(kp) <= 1:
                continue
            if '提示' in kp and len(kp) < 15:
                continue
            # 过滤括号注释行（如「（仅列出你答对的题目对应的知识点）」这类 AI 的说明语，不是知识点名）
            if kp.startswith('（') or kp.startswith('('):
                continue
            # 去掉多余说明（如 "知识点名称" 表格头、AI 的总结语）
            if re.match(r'^知识点名称|^注意|^💡|^💭|^📌\s*提示|^✅', kp):
                continue
            recommended_kps.append(kp)

    # 提取薄弱知识点（从 ## 🔴 薄弱知识点诊断 中提取名称）
    weak_kps = []
    weak_match = re.search(
        r'#{2,}\s*🔴\s*薄弱知识点诊断[^\n]*\n+(.*?)(?=\n#{2,}\s|\Z)',
        feedback_text, re.DOTALL
    )
    if weak_match:
        weak_body = weak_match.group(1)
        for line in weak_body.strip().split('\n'):
            raw = line.strip()
            if not raw or len(raw) <= 1:
                continue
            if raw.startswith('#') or raw.startswith('>'):
                continue
            line = raw.lstrip('-•·>* ').strip()
            if not line or len(line) <= 1:
                continue
            # 跳过表格分隔行和表头标题
            if re.match(r'^\|[-|\s]+\|$', line) or line.startswith('|---'):
                continue
            if re.match(r'^知识点名称|^薄弱程度', line):
                continue
            # 从表格行中提取第一列（知识点名称）
            if line.startswith('|'):
                cols = [c.strip() for c in line.split('|')]
                if len(cols) >= 2 and cols[1]:
                    first_col = cols[1]
                    name_match = re.match(r'\*\*(.+?)\*\*', first_col)
                    if name_match:
                        kp_name = name_match.group(1).strip()
                        # 去掉括号内的补充说明
                        kp_name = re.sub(r'[（(][^)）]*[)）]', '', kp_name).strip()
                        if kp_name and len(kp_name) > 1:
                            weak_kps.append(kp_name)
                continue
            # 普通列表行：取 - 或数字后的知识点名称部分
            name_match = re.match(r'[-\d.、]+(.+)', line)
            kp_name = name_match.group(1).strip() if name_match else line
            # 去掉程度标注
            kp_name = re.sub(r'[（(]薄弱程度[：:][^)）]+[)）]', '', kp_name).strip()
            kp_name = re.sub(r'[（(]严重|中等|轻微[)）]', '', kp_name).strip()
            # 过滤掉提示/注意/警告等非知识点行
            if kp_name and len(kp_name) > 1:
                if re.match(r'^[⚠️💡💭📌注意提示]', kp_name):
                    continue
                weak_kps.append(kp_name)

    return feedback_text, recommended_kps, weak_kps


def _save_feedback_side_effects(request, course_id, feedback_text):
    """step4 报告的落库副作用：收集错题进错题本 + 存 ChatMessage（统计练习次数用）。"""
    wrong_questions_raw = request.POST.get("wrong_questions", "")
    if wrong_questions_raw:
        try:
            wrong_list = json.loads(wrong_questions_raw)
            if isinstance(wrong_list, list):
                for wq in wrong_list:
                    if not isinstance(wq, dict):
                        continue
                    _save_wrong_question(
                        user=request.user, course_id=course_id,
                        kp_name=wq.get("kp", ""), source='practice', source_id=None,
                        qtype=wq.get("qtype") or 'single', stem=wq.get("stem", ""),
                        options=wq.get("options"), answer=wq.get("answer", ""),
                        my_answer=wq.get("my_answer", ""),
                    )
        except (json.JSONDecodeError, TypeError):
            pass

    ChatMessage.objects.create(
        user=request.user, course_id=course_id,
        role='assistant', content=feedback_text
    )


@login_required
def study_step4(request):
    """Step 4: 即时反馈纠错"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    answer = request.POST.get("answer", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    correct_answers = request.POST.get("correct_answers", "")
    score = request.POST.get("score", "")  # 前端已算好的正确率，如 "4/10"
    if not answer:
        return JsonResponse({"error": "请输入你的回答"}, status=400)

    from .llm_client import llm_client, build_feedback_prompt
    kp_names = request.session.get('test_kp_names', [])
    messages = build_feedback_prompt(question, answer, correct_answers, score, kp_names)
    result = llm_client.chat(messages, max_tokens=8000, timeout=180)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    feedback_text, recommended_kps, weak_kps = _parse_feedback_kps(result["content"])
    _save_feedback_side_effects(request, course_id, feedback_text)
    return JsonResponse({
        "result": feedback_text,
        "recommended_kps": recommended_kps,
        "weak_kps": weak_kps,
    })


@login_required
def study_step4_stream(request):
    """Step 4: 即时反馈纠错（流式输出）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    question = request.POST.get("question", "").strip()
    answer = request.POST.get("answer", "").strip()
    course_id = request.POST.get("course_id", "course_net002").strip()
    correct_answers = request.POST.get("correct_answers", "")
    score = request.POST.get("score", "")  # 前端已算好的正确率，如 "4/10"
    if not answer:
        return JsonResponse({"error": "请输入你的回答"}, status=400)

    from .llm_client import llm_client, build_feedback_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    kp_names = request.session.get('test_kp_names', [])
    messages = build_feedback_prompt(question, answer, correct_answers, score, kp_names)

    def event_stream():
        for ev, payload in _stream_llm(messages, max_tokens=8000):
            if ev == "content":
                yield _sse("content", json.dumps(payload, ensure_ascii=False))
            else:
                text = payload["text"]
                if not text:
                    text = f"抱歉，AI 生成学习报告失败（{payload['error'] or '未知错误'}）"
                    yield _sse("content", json.dumps({"text": text}, ensure_ascii=False))
                    yield _sse("done", json.dumps({"text": text, "recommended_kps": [], "weak_kps": []}, ensure_ascii=False))
                    return
                feedback_text, recommended_kps, weak_kps = _parse_feedback_kps(text)
                _save_feedback_side_effects(request, course_id, feedback_text)
                yield _sse("done", json.dumps({
                    "text": feedback_text,
                    "recommended_kps": recommended_kps,
                    "weak_kps": weak_kps,
                }, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@login_required
def study_review_graph(request):
    """根据错题生成复习知识图谱（预览或写入）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    # 确认写入模式
    if request.POST.get("confirm") == "1":
        kps_json = request.POST.get("kps", "[]")
        rels_json = request.POST.get("relations", "[]")
        course_id = request.POST.get("course_id", "course_net002").strip()
        try:
            kps = json.loads(kps_json)
            relations = json.loads(rels_json)
        except json.JSONDecodeError:
            return JsonResponse({"error": "数据格式错误"}, status=400)
        if not kps:
            return JsonResponse({"error": "没有知识点数据"}, status=400)
        return _write_kps_to_neo4j(kps, relations, course_id)

    # 预览模式：生成但不写入
    question_text = request.POST.get("question", "")
    student_answers = request.POST.get("answer", "")
    course_id = request.POST.get("course_id", "course_net002").strip()
    if not student_answers:
        return JsonResponse({"error": "请先完成测试"}, status=400)

    from .llm_client import llm_client, build_review_graph_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id
    wrong_summary = f"试题：\n{question_text[:2000]}\n\n学生答案：\n{student_answers}"
    messages = build_review_graph_prompt(wrong_summary, course_name)
    result = llm_client.chat(messages, temperature=0.3, max_tokens=3000)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    raw = result["content"].strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1]
        if raw.endswith("```"): raw = raw[:-3]

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return JsonResponse({"error": "AI 返回格式异常"}, status=500)

    kps = data.get("knowledge_points", [])
    relations = data.get("relations", [])
    if not kps:
        return JsonResponse({"error": "未生成复习知识点"}, status=400)

    # 返回预览数据（不写入）
    nodes = [{
        "id": kp.get("kp_id", f"r_{i}"),
        "name": kp.get("name", ""),
        "category": kp.get("category", "复习"),
        "difficulty": kp.get("difficulty", 2),
        "content": kp.get("content", ""),
    } for i, kp in enumerate(kps)]
    edges = [{
        "source": r.get("from", ""),
        "target": r.get("to", ""),
        "type": r.get("type", "RELATED_TO"),
    } for r in relations]

    return JsonResponse({
        "preview": True,
        "nodes": nodes,
        "edges": edges,
        "kps": kps,
        "relations": relations,
    })


@login_required
def personal_stats(request):
    """个人学习统计"""
    import re
    from datetime import timedelta
    from django.utils import timezone

    course_id = (request.GET.get("course_id") or "").strip()
    # 未指定课程时，汇总全部课程的统计（进入页面即显示总数，而非 0）
    mastered_qs = StudentMastery.objects.filter(user=request.user)
    chat_qs = ChatMessage.objects.filter(user=request.user, role='assistant')
    if course_id:
        mastered_qs = mastered_qs.filter(course_id=course_id)
        chat_qs = chat_qs.filter(course_id=course_id)
    mastered = mastered_qs.count()
    total_chats = chat_qs.count()

    # 本月正确率
    today = timezone.now().date()
    month_start = today.replace(day=1)
    month_fb = chat_qs.filter(content__icontains='📊', created_at__date__gte=month_start)
    scores = []
    for fb in month_fb:
        m = re.search(r'(\d+)\s*/\s*(\d+)', fb.content)
        if m:
            scores.append(round(int(m.group(1)) / int(m.group(2)) * 100))
    month_accuracy = round(sum(scores) / len(scores)) if scores else None

    return JsonResponse({
        "mastered": mastered,
        "practices": total_chats,
        "accuracy": month_accuracy,
        "test_count": len(scores),
    })


@login_required
def learning_report(request):
    """学习报告（知识点导向：已掌握 / 薄弱 / 推荐下一步）"""
    import re
    from datetime import timedelta
    from django.utils import timezone

    course_id = request.GET.get("course_id", "course_net002")
    period = request.GET.get("period", "week")  # week / month

    today = timezone.now().date()
    if period == "month":
        start = today.replace(day=1)
        label = f"{today.month}月"
    else:
        start = today - timedelta(days=today.weekday())
        label = "本周"

    # 1. 该时间段掌握的知识点（名称来自 Neo4j）
    mastered_qs = StudentMastery.objects.filter(
        user=request.user, course_id=course_id, mastered_at__date__gte=start
    )
    mastered_kps = []
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                for m in mastered_qs:
                    result = session.run(
                        "MATCH (kp:KnowledgePoint {kp_id: $id}) RETURN kp.kp_name as name, kp.difficulty as d",
                        id=m.kp_id
                    )
                    rec = result.single()
                    name = rec["name"] if rec else m.kp_id
                    mastered_kps.append({"name": name, "difficulty": rec["d"] if rec else 2})
    except Exception:
        mastered_kps = [{"name": m.kp_id, "difficulty": 2} for m in mastered_qs]

    # 2. 从批改反馈中提取薄弱知识点（反馈内容含「📊」标记）
    fb_list = ChatMessage.objects.filter(
        user=request.user, course_id=course_id, role='assistant',
        content__icontains='📊', created_at__date__gte=start
    ).order_by('-created_at')
    test_count = fb_list.count()
    weak_kps_set = set()
    for fb in fb_list:
        # 提取弱知识点关键词（从"需重点复习"等段落）
        weak_section = re.search(r'需重点复习[\s\S]*?((?:\n[-•·]\s*.+)+)', fb.content)
        if weak_section:
            for line in weak_section.group(1).strip().split('\n'):
                name = re.sub(r'^[-•·]\s*', '', line).strip()
                if len(name) > 1:
                    weak_kps_set.add(name)
    weak_kps = [{"name": n} for n in weak_kps_set]

    # 3. 全部知识点清单 + 推荐下一步学习（未掌握按难度升序）
    all_mastered = set(StudentMastery.objects.filter(
        user=request.user, course_id=course_id
    ).values_list('kp_id', flat=True))
    all_kps = _get_course_kps(course_id) or []
    total_kps = len(all_kps)
    recommended = []
    for kp in sorted(all_kps, key=lambda k: k.get("difficulty") or 2):
        if kp["id"] not in all_mastered:
            recommended.append({"name": kp["name"], "difficulty": kp.get("difficulty") or 2})
            if len(recommended) >= 8:
                break

    # 总计数（Neo4j 不可用或课程无知识点时兜底，避免分母为 0）
    total_mastered_all = len(all_mastered)
    if total_kps == 0:
        total_kps = total_mastered_all

    today_checked = DailyCheckIn.objects.filter(user=request.user, date=today).exists()

    return JsonResponse({
        'period': period, 'label': label,
        'mastered_kps': mastered_kps,
        'weak_kps': weak_kps,
        'recommended_kps': recommended,
        'test_count': test_count,
        'total_mastered': total_mastered_all,
        'total_kps': total_kps,
    })


@teacher_required
def generate_plan(request):
    """AI 生成教学计划"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    from django.db.models import Count
    course_id = request.POST.get("course_id", "course_net002").strip()
    classroom_id = request.POST.get("classroom_id", "").strip()

    # 收集掌握数据：指定班级的学生，或所有已审核学生
    student_ids = _resolve_student_ids(classroom_id)

    total_students = len(set(student_ids))
    if total_students == 0:
        return JsonResponse({"error": "没有学生数据"}, status=400)

    stats_qs = StudentMastery.objects.filter(
        course_id=course_id, user_id__in=student_ids
    ).values('kp_id').annotate(count=Count('id'))

    # 获取知识点名称（批量查询，避免逐条查询导致慢）
    stats_list = [{"kp_id": s["kp_id"], "count": s["count"],
                   "rate": round(s["count"] / total_students * 100)} for s in stats_qs]
    try:
        kp_ids = [s["kp_id"] for s in stats_list]
        with get_graph_db() as db:
            with db.driver.session() as session:
                result = session.run(
                    "MATCH (kp:KnowledgePoint) WHERE kp.kp_id IN $ids RETURN kp.kp_id as kp_id, kp.kp_name as name",
                    ids=kp_ids
                )
                name_map = {r["kp_id"]: r["name"] for r in result}
        mastery_data = [{**s, "name": name_map.get(s["kp_id"], s["kp_id"])} for s in stats_list]
    except Exception:
        mastery_data = [{**s, "name": s["kp_id"]} for s in stats_list]

    # 课程名
    course_name = course_id
    try:
        course = Course.objects.get(neo4j_course_id=course_id)
        course_name = course.name
    except Course.DoesNotExist:
        pass

    # 调用 LLM
    from .llm_client import llm_client, build_teaching_plan_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_teaching_plan_prompt(mastery_data, course_name)
    result = llm_client.chat(messages, max_tokens=1500)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    return JsonResponse({
        "plan": result["content"],
        "data": mastery_data,
    })


@teacher_required
def generate_plan_stream(request):
    """AI 生成教学计划（流式输出）"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    from django.db.models import Count
    course_id = request.POST.get("course_id", "course_net002").strip()
    classroom_id = request.POST.get("classroom_id", "").strip()

    student_ids = _resolve_student_ids(classroom_id)
    total_students = len(set(student_ids))
    if total_students == 0:
        return JsonResponse({"error": "没有学生数据"}, status=400)

    stats_qs = StudentMastery.objects.filter(
        course_id=course_id, user_id__in=student_ids
    ).values('kp_id').annotate(count=Count('id'))

    stats_list = [{"kp_id": s["kp_id"], "count": s["count"],
                   "rate": round(s["count"] / total_students * 100)} for s in stats_qs]
    try:
        kp_ids = [s["kp_id"] for s in stats_list]
        with get_graph_db() as db:
            with db.driver.session() as session:
                result = session.run(
                    "MATCH (kp:KnowledgePoint) WHERE kp.kp_id IN $ids RETURN kp.kp_id as kp_id, kp.kp_name as name",
                    ids=kp_ids
                )
                name_map = {r["kp_id"]: r["name"] for r in result}
        mastery_data = [{**s, "name": name_map.get(s["kp_id"], s["kp_id"])} for s in stats_list]
    except Exception:
        mastery_data = [{**s, "name": s["kp_id"]} for s in stats_list]

    course_name = course_id
    try:
        course = Course.objects.get(neo4j_course_id=course_id)
        course_name = course.name
    except Course.DoesNotExist:
        pass

    from .llm_client import llm_client, build_teaching_plan_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_teaching_plan_prompt(mastery_data, course_name)

    def event_stream():
        for ev, payload in _stream_llm(messages, max_tokens=1500):
            if ev == "content":
                yield _sse("content", json.dumps(payload, ensure_ascii=False))
            else:
                text = payload["text"]
                if not text:
                    text = f"抱歉，AI 生成教学计划失败（{payload['error'] or '未知错误'}）"
                    yield _sse("content", json.dumps({"text": text}, ensure_ascii=False))
                yield _sse("done", json.dumps({"text": text}, ensure_ascii=False))

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@teacher_required
def teacher_video_slides(request):
    """教师端：根据班级学情自动生成教学视频"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    course_id = request.POST.get("course_id", "").strip()
    classroom_id = request.POST.get("classroom_id", "").strip()
    if not course_id:
        return JsonResponse({"error": "请选择课程"}, status=400)

    # 1. 获取学生范围：指定班级的学生，或所有已审核学生
    student_ids = _resolve_student_ids(classroom_id)
    if classroom_id:
        room = Classroom.objects.filter(id=int(classroom_id)).first()
        class_name = room.name if room else "所选班级"
    else:
        class_name = "所有学生"

    student_ids = list(set(student_ids))
    total_students = len(student_ids)
    if total_students == 0:
        return JsonResponse({"error": "该班级没有学生"}, status=400)

    # 2. 统计每个 KP 的掌握率
    from django.db.models import Count
    stats = list(StudentMastery.objects.filter(
        course_id=course_id, user_id__in=student_ids
    ).values('kp_id').annotate(count=Count('id')).order_by('count'))

    if not stats:
        return JsonResponse({"error": "该课程暂无掌握数据"}, status=400)

    # 3. 获取 KP 名称（从 Neo4j）并计算掌握率
    kp_list = []
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                for s in stats:
                    rate = round(s["count"] / total_students * 100)
                    result = session.run(
                        "MATCH (kp:KnowledgePoint {kp_id: $id}) RETURN kp.kp_name as name, kp.content as content",
                        id=s["kp_id"]
                    )
                    rec = result.single()
                    name = rec["name"] if rec else s["kp_id"]
                    content = rec["content"] if rec else ""
                    kp_list.append({
                        "kp_id": s["kp_id"], "name": name, "content": content,
                        "rate": rate, "count": s["count"]
                    })
    except Exception:
        return JsonResponse({"error": "获取知识点信息失败"}, status=500)

    # 4. 分离薄弱/已掌握 KP
    kp_list.sort(key=lambda x: x["rate"])
    weak_kps = [k for k in kp_list if k["rate"] < 50][:10]
    strong_kps = [k for k in kp_list if k["rate"] >= 70][:5]
    class_avg_rate = round(sum(k["rate"] for k in kp_list) / len(kp_list)) if kp_list else 0

    if not weak_kps:
        weak_kps = kp_list[:6]  # 如果都掌握得好，取相对最低的

    # 5. 获取课程名
    course_name = course_id
    try:
        course = Course.objects.get(neo4j_course_id=course_id)
        course_name = course.name
    except Course.DoesNotExist:
        pass

    # 6. LLM 设计幻灯片（后台线程执行，避免阻塞）
    from .llm_client import llm_client, build_teacher_video_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    slide_count = min(max(len(weak_kps) + 1, 6), 15)
    messages = build_teacher_video_prompt(course_name, class_name, weak_kps, strong_kps, class_avg_rate, slide_count=slide_count)

    import threading
    video = GeneratedVideo.objects.create(
        user=request.user, kind='teacher', course_id=course_id,
        title='生成中...', status='generating', progress='0/0',
        extra_json=json.dumps({"class_name": class_name, "class_avg_rate": class_avg_rate}, ensure_ascii=False))
    # 每个账号最多保留 10 个生成视频，超出自动删除最旧的
    _enforce_generated_video_limit(request.user)
    threading.Thread(target=_run_video_generation,
                     args=(video.id, messages, course_name), daemon=True).start()
    return JsonResponse({"ok": True, "video_id": video.id})


# -------------------------- 保存的视频 --------------------------
# 每个账号最多保留的「生成视频」数量，超出自动删除最旧的
MAX_GENERATED_VIDEOS = 10


def _delete_generated_videos(videos):
    """删除生成视频记录，并清理对应幻灯片图片文件，返回删除条数。"""
    import os
    for v in videos:
        if v.slides_json:
            try:
                slides = json.loads(v.slides_json)
                for s in slides:
                    if not isinstance(s, dict):
                        continue
                    url = s.get("image_url", "") or ""
                    if not url:
                        continue
                    fname = os.path.basename(url)
                    if not fname:
                        continue
                    fpath = os.path.join(settings.MEDIA_ROOT, 'generated', fname)
                    if os.path.exists(fpath):
                        os.remove(fpath)
            except (json.JSONDecodeError, TypeError):
                pass
    ids = [v.id for v in videos]
    return GeneratedVideo.objects.filter(id__in=ids).delete()[0] if ids else 0


def _enforce_generated_video_limit(user, limit=MAX_GENERATED_VIDEOS):
    """一个账号最多保留 limit 个生成视频，超出则自动删除最旧的。"""
    videos = list(GeneratedVideo.objects.filter(user=user).order_by('-created_at'))
    overflow = videos[limit:]
    if not overflow:
        return 0
    return _delete_generated_videos(overflow)


def _sweep_stale_videos():
    """把长时间仍处于「生成中」的视频标记为失败（守护线程被进程重启打断导致卡死）。"""
    from datetime import timedelta
    cutoff = timezone.now() - timedelta(minutes=30)
    return GeneratedVideo.objects.filter(
        status='generating', created_at__lt=cutoff
    ).update(status='error', error='生成中断（服务器重启或超时），请重新生成', progress='')


@login_required
def video_list(request):
    _sweep_stale_videos()
    videos = []
    for v in GeneratedVideo.objects.filter(user=request.user).order_by('-created_at'):
        slides = []
        if v.slides_json:
            try:
                slides = json.loads(v.slides_json)
                if not isinstance(slides, list):
                    slides = []
            except json.JSONDecodeError:
                slides = []
        
        # 提取 kp_ids
        kp_ids = ""
        if v.extra_json:
            try:
                extra = json.loads(v.extra_json)
                kp_ids = extra.get("kp_ids", "")
            except json.JSONDecodeError:
                pass

        videos.append({
            "id": v.id,
            "title": v.title,
            "kind": v.kind,
            "kind_display": dict(GeneratedVideo.KIND_CHOICES).get(v.kind, ''),
            "course_id": v.course_id,
            "status": v.status,
            "progress": v.progress,
            "error": v.error,
            "created_at": _format_dt(v.created_at),
            "total_slides": len(slides),
            "slides": slides,
            "kp_ids": kp_ids,          # ← 新增
        })
    return JsonResponse({"videos": videos})


@login_required
def video_delete(request):
    """删除保存的教学视频（单个或批量），并清理对应图片文件"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)
    vid = request.POST.get("video_id", "")
    ids = request.POST.get("ids", "")
    try:
        if ids:
            id_list = [int(x) for x in ids.split(",") if x.strip()]
        elif vid:
            id_list = [int(vid)]
        else:
            return JsonResponse({"error": "缺少参数"}, status=400)
    except ValueError:
        return JsonResponse({"error": "参数错误"}, status=400)

    targets = GeneratedVideo.objects.filter(user=request.user, id__in=id_list)
    deleted = _delete_generated_videos(targets)
    return JsonResponse({"ok": True, "deleted": deleted,
                         "total": GeneratedVideo.objects.filter(user=request.user).count()})


# -------------------------- 学生个人学习报告 --------------------------
@login_required
def student_report(request):
    """学生个人学习报告：任务正确率 + 自测正确率 + 个性化学习路线"""
    from django.db.models import Count
    user = request.user
    course_id = request.GET.get("course_id", "")

    # 1. 获取学生所在班级的任务
    joined_rooms = ClassroomMember.objects.filter(student=user).values_list('classroom_id', flat=True)
    tasks_qs = LearningTask.objects.filter(classroom_id__in=joined_rooms)
    if course_id:
        try:
            course = Course.objects.get(neo4j_course_id=course_id)
            tasks_qs = tasks_qs.filter(course_id=course.id)
        except Course.DoesNotExist:
            pass
    tasks_qs = tasks_qs.select_related('course', 'classroom').order_by('-created_at')[:20]

    # 2. 计算任务正确率：任务指定的 KP 中，学生已掌握的比例
    task_reports = []
    all_task_kp_ids = set()
    for t in tasks_qs:
        kp_list = [k.strip() for k in t.kp_ids.split(",") if k.strip()] if t.kp_ids else []
        mastered_count = 0
        if kp_list:
            mastered_count = StudentMastery.objects.filter(
                user=user, course_id=t.course.neo4j_course_id, kp_id__in=kp_list
            ).count()
            all_task_kp_ids.update(kp_list)
        rate = round(mastered_count / len(kp_list) * 100) if kp_list else None
        task_reports.append({
            "id": t.id, "title": t.title,
            "course_name": t.course.name, "classroom": t.classroom.name,
            "kp_total": len(kp_list), "kp_mastered": mastered_count,
            "rate": rate, "created_at": t.created_at.strftime("%m-%d %H:%M"),
        })

    task_avg_rate = None
    task_rates = [t["rate"] for t in task_reports if t["rate"] is not None]
    if task_rates:
        task_avg_rate = round(sum(task_rates) / len(task_rates))

    # 3. 自测正确率：从 ChatMessage 中提取测试成绩
    test_messages = ChatMessage.objects.filter(
        user=user, role='assistant',
        content__icontains='正确率'
    ).order_by('-created_at')[:20]

    test_scores = []
    import re
    for msg in test_messages:
        score = total = None
        m = re.search(r'正确率\s*[:：]?\s*(\d+)\s*[/／]\s*(\d+)', msg.content)
        if m:
            score, total = int(m.group(1)), int(m.group(2))
        else:
            m = re.search(r'(\d+)\s*[/／]\s*(\d+)\s*[题道]', msg.content)
            if m:
                score, total = int(m.group(1)), int(m.group(2))
            else:
                # Try X/10 or similar format inside 📊 content
                m = re.search(r'([\d]+)\s*/\s*(\d+)', msg.content)
                if m:
                    score, total = int(m.group(1)), int(m.group(2))
        if score is not None and total is not None:
            test_scores.append({
                "score": score, "total": total,
                "rate": round(score / total * 100) if total > 0 else 0,
                "date": msg.created_at.strftime("%m-%d %H:%M"),
            })

    test_avg_rate = round(sum(s["rate"] for s in test_scores) / len(test_scores)) if test_scores else None
    test_total_questions = sum(s["total"] for s in test_scores)
    test_total_correct = sum(s["score"] for s in test_scores)

    # 4. 薄弱知识点：任务中未掌握的 KP
    weak_kps = []
    if all_task_kp_ids:
        mastered_set = set(StudentMastery.objects.filter(
            user=user, kp_id__in=all_task_kp_ids
        ).values_list('kp_id', flat=True))
        weak_ids = all_task_kp_ids - mastered_set
        if weak_ids:
            try:
                with get_graph_db() as db:
                    with db.driver.session() as session:
                        for wid in weak_ids:
                            r = session.run(
                                "MATCH (kp:KnowledgePoint {kp_id: $id}) RETURN kp.kp_name as name, kp.category as cat",
                                id=wid
                            ).single()
                            if r:
                                weak_kps.append({"id": wid, "name": r["name"], "cat": r["cat"] or "其他"})
            except Exception:
                pass

    # 5. 课程整体掌握率
    total_kps = 0
    total_mastered = 0
    if course_id:
        total_kps = len(_get_course_kps(course_id) or [])
        total_mastered = StudentMastery.objects.filter(
            user=user, course_id=course_id
        ).values_list('kp_id', flat=True).distinct().count()

    # 5. 薄弱知识点前置依赖：从 Neo4j 查学习路径
    weak_with_prereqs = []
    if weak_kps and course_id:
        try:
            with get_graph_db() as db:
                with db.driver.session() as session:
                    for wk in weak_kps[:10]:
                        # 找前置知识点
                        prereq_result = session.run(
                            "MATCH (kp:KnowledgePoint {kp_id: $id})-[:PREREQUISITE]->(pre:KnowledgePoint) "
                            "RETURN pre.kp_name as name, pre.kp_id as id",
                            id=wk["id"]
                        )
                        prereqs = [{"name": r["name"], "id": r["id"]} for r in prereq_result]
                        # 找后置知识点（学了之后才能学的）
                        post_result = session.run(
                            "MATCH (post:KnowledgePoint)-[:PREREQUISITE]->(kp:KnowledgePoint {kp_id: $id}) "
                            "RETURN post.kp_name as name, post.kp_id as id",
                            id=wk["id"]
                        )
                        blocked = [{"name": r["name"], "id": r["id"]} for r in post_result]
                        weak_with_prereqs.append({
                            **wk,
                            "prerequisites": prereqs,
                            "blocks_learning": blocked,
                        })
        except Exception:
            pass

    return JsonResponse({
        "task_reports": task_reports,
        "task_avg_rate": task_avg_rate,
        "test_reports": test_scores,
        "test_avg_rate": test_avg_rate,
        "test_total_questions": test_total_questions,
        "test_total_correct": test_total_correct,
        "weak_kps": weak_kps,
        "weak_with_prereqs": weak_with_prereqs,
        "overall_mastered": total_mastered,
        "overall_total": total_kps,
        "overall_rate": round(total_mastered / total_kps * 100) if total_kps > 0 else None,
    })


@login_required
def ai_learning_path(request):
    """AI 生成个性化学习路径"""
    if request.method != "POST":
        return JsonResponse({"error": "仅支持 POST"}, status=405)

    user = request.user
    course_id = request.POST.get("course_id", "").strip()
    if not course_id:
        return JsonResponse({"error": "缺少 course_id"}, status=400)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    # 获取所有知识点及掌握状态
    kps = _get_course_kps(course_id)
    if not kps:
        return JsonResponse({"error": "课程无知识点"}, status=400)

    mastered_ids = set(StudentMastery.objects.filter(
        user=user, course_id=course_id
    ).values_list('kp_id', flat=True))

    mastery_data = []
    for kp in kps:
        mastery_data.append({
            "name": kp.get("name", ""),
            "id": kp.get("id", ""),
            "difficulty": kp.get("difficulty", 2),
            "mastered": kp["id"] in mastered_ids,
        })

    from .llm_client import llm_client, build_student_learning_path_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM 未配置"}, status=503)

    messages = build_student_learning_path_prompt(course_name, mastery_data)
    result = llm_client.chat(messages, temperature=0.7, max_tokens=2000, timeout=60)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    raw = result["content"].strip()
    if raw.startswith("```json"):
        raw = raw[7:]
    elif raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    try:
        path_data = json.loads(raw)
    except json.JSONDecodeError as e:
        return JsonResponse({"error": f"AI 格式异常: {str(e)[:100]}", "raw": raw[:500]}, status=500)

    return JsonResponse({"path": path_data})


# -------------------------- 学习徽章与等级 --------------------------
def _check_and_award_badges(user):
    """检查并自动颁发徽章"""
    from datetime import timedelta
    from django.utils import timezone

    earned = set(UserBadge.objects.filter(user=user).values_list('badge_key', flat=True))
    new_badges = []

    # 统计
    total_mastered = StudentMastery.objects.filter(user=user).count()
    total_questions = ChatMessage.objects.filter(user=user, role='assistant').count()
    # 测试次数（有批改记录的）
    test_count = ChatMessage.objects.filter(user=user, role='assistant', content__icontains='📊').count()
    # 讨论发言
    post_count = ClassPost.objects.filter(author=user).count()

    checks = [
        ('newcomer', True),
        ('explorer', total_mastered >= 10),
        ('scholar', total_mastered >= 30),
        ('master', total_mastered >= 50),
        ('asker', total_questions >= 10),
        ('practitioner', test_count >= 5),
        ('helper', post_count >= 5),
    ]

    # 满分检测
    if 'perfect' not in earned:
        perfect = ChatMessage.objects.filter(
            user=user, role='assistant', content__iregex=r'得分[：:]\s*10\s*/\s*10'
        ).exists()
        if perfect:
            checks.append(('perfect', True))

    # 连续学习检测
    if 'streak3' not in earned or 'streak7' not in earned:
        dates = set()
        for m in ChatMessage.objects.filter(user=user).dates('created_at', 'day'):
            dates.add(m)
        for m in StudentMastery.objects.filter(user=user).dates('mastered_at', 'day'):
            dates.add(m)
        dates = sorted(dates, reverse=True)
        if dates:
            today = timezone.now().date()
            streak = 0
            for d in dates:
                if (today - d).days == streak:
                    streak += 1
                else:
                    break
            if 'streak3' not in earned and streak >= 3:
                checks.append(('streak3', True))
            if 'streak7' not in earned and streak >= 7:
                checks.append(('streak7', True))

    for key, ok in checks:
        if ok and key not in earned:
            UserBadge.objects.create(user=user, badge_key=key)
            new_badges.append(key)

    return new_badges


@login_required
def user_level(request):
    """用户等级 + 徽章"""
    new_badges = _check_and_award_badges(request.user)
    badges_qs = UserBadge.objects.filter(user=request.user)
    all_badges = {}

    for key, info in UserBadge.BADGES.items():
        earned = badges_qs.filter(badge_key=key).exists()
        all_badges[key] = {**info, 'earned': earned}

    # 等级：基于总活动点数
    mastered = StudentMastery.objects.filter(user=request.user).count()
    q_count = ChatMessage.objects.filter(user=request.user).count()
    points = mastered * 10 + q_count * 2
    if points < 20: level, lname = 1, '见习生 🌱'
    elif points < 100: level, lname = 2, '学习者 📚'
    elif points < 300: level, lname = 3, '探索者 🔍'
    elif points < 800: level, lname = 4, '进阶者 🚀'
    else: level, lname = 5, '大学者 🎓'

    return JsonResponse({
        'level': level,
        'level_name': lname,
        'points': points,
        'badges': all_badges,
        'new_badges': new_badges,
    })


@login_required
def check_in(request):
    """每日打卡"""
    from django.utils import timezone
    today = timezone.now().date()
    _, created = DailyCheckIn.objects.get_or_create(user=request.user, date=today)

    # 计算连续打卡天数
    streak = 0
    d = today
    while DailyCheckIn.objects.filter(user=request.user, date=d).exists():
        streak += 1
        d -= __import__('datetime').timedelta(days=1)

    if created:
        return JsonResponse({'msg': '打卡成功！', 'streak': streak, 'today': today.isoformat()})
    return JsonResponse({'msg': '今天已经打过卡啦~', 'streak': streak, 'today': today.isoformat()})


@login_required
def checkin_status(request):
    """打卡状态 + 历史"""
    from datetime import timedelta
    from django.utils import timezone
    today = timezone.now().date()

    # 最近4周打卡（28天）
    checked_dates = list(
        DailyCheckIn.objects.filter(
            user=request.user, date__gte=today - timedelta(days=27)
        ).values_list('date', flat=True)
    )
    checked_dates = sorted([str(d) for d in checked_dates])

    # 连续天数
    streak = 0
    d = today
    while DailyCheckIn.objects.filter(user=request.user, date=d).exists():
        streak += 1
        d -= timedelta(days=1)

    total = DailyCheckIn.objects.filter(user=request.user).count()
    return JsonResponse({
        'streak': streak, 'total': total,
        'checked_dates': checked_dates,
    })

def download_pptx(request, course_id, classroom_id=None):
    # 获取幻灯片数据（从数据库或实时生成）
    slides = ...  # 从 GeneratedVideo 或直接生成
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for slide_data in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        # 标题
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12), Inches(1))
        title_box.text_frame.text = slide_data['title']
        title_box.text_frame.paragraphs[0].font.size = Pt(44)
        title_box.text_frame.paragraphs[0].font.bold = True
        # 要点
        left = Inches(0.5)
        top = Inches(1.5)
        width = Inches(5.5)
        height = Inches(0.5)
        for i, point in enumerate(slide_data['points']):
            if i >= 8:
                break
            tb = slide.shapes.add_textbox(
                left + (i % 2) * Inches(6),
                top + (i // 2) * Inches(0.6),
                width, height
            )
            tb.text_frame.text = point
            tb.text_frame.paragraphs[0].font.size = Pt(18)
            tb.text_frame.paragraphs[0].font.color.rgb = RGBColor(55, 55, 75)

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    response['Content-Disposition'] = 'attachment; filename="高质量教学PPT.pptx"'
    prs.save(response)
    return response

@login_required
def student_ppt_download(request):
    if request.method != "POST":
        return JsonResponse({"error": "仅支持POST"}, status=405)

    course_id = request.POST.get("course_id", "").strip()
    kp_ids = request.POST.get("kp_ids", "").strip()
    if not course_id or not kp_ids:
        return JsonResponse({"error": "缺少参数"}, status=400)

    # 获取知识点
    selected_ids = set(kp_ids.split(","))
    kps = _get_course_kps(course_id)
    selected_kps = [kp for kp in kps if kp["id"] in selected_ids]
    if not selected_kps:
        return JsonResponse({"error": "未找到知识点"}, status=400)

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id

    from .llm_client import llm_client, build_video_slides_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM未配置"}, status=503)

    slide_count = min(max(len(selected_kps)//2 + 1, 3), 6)
    messages = build_video_slides_prompt(course_name, selected_kps, slide_count=slide_count)
    result = llm_client.chat(messages, temperature=0.6, max_tokens=8000, timeout=120)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    # 解析JSON（使用已有的 _extract_json_from_text）
    raw = result["content"]
    data = _extract_json_from_text(raw)
    if not data:
        return JsonResponse({"error": "AI返回格式异常"}, status=500)

    slides = data.get("slides", [])
    video_title = data.get("title", course_name)

    pptx_bytes = generate_pptx_bytes(video_title, slides)
    response = HttpResponse(pptx_bytes, content_type='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    response['Content-Disposition'] = f'attachment; filename="{video_title}.pptx"'
    return response

@login_required
def teacher_ppt_download(request):
    if request.method != "POST":
        return JsonResponse({"error": "仅支持POST"}, status=405)

    course_id = request.POST.get("course_id", "").strip()
    classroom_id = request.POST.get("classroom_id", "").strip()
    if not course_id:
        return JsonResponse({"error": "请选择课程"}, status=400)

    # 获取班级学情（同 teacher_video_slides 逻辑）
    student_ids = _resolve_student_ids(classroom_id)
    student_ids = list(set(student_ids))
    total_students = len(student_ids)
    if total_students == 0:
        return JsonResponse({"error": "该班级没有学生"}, status=400)

    from django.db.models import Count
    stats = list(StudentMastery.objects.filter(
        course_id=course_id, user_id__in=student_ids
    ).values('kp_id').annotate(count=Count('id')).order_by('count'))

    if not stats:
        return JsonResponse({"error": "该课程暂无掌握数据"}, status=400)

    # 获取 KP 名称和内容
    kp_list = []
    try:
        with get_graph_db() as db:
            with db.driver.session() as session:
                for s in stats:
                    rate = round(s["count"] / total_students * 100)
                    result = session.run(
                        "MATCH (kp:KnowledgePoint {kp_id: $id}) RETURN kp.kp_name as name, kp.content as content",
                        id=s["kp_id"]
                    )
                    rec = result.single()
                    name = rec["name"] if rec else s["kp_id"]
                    content = rec["content"] if rec else ""
                    kp_list.append({
                        "kp_id": s["kp_id"], "name": name, "content": content,
                        "rate": rate, "count": s["count"]
                    })
    except Exception:
        return JsonResponse({"error": "获取知识点信息失败"}, status=500)

    kp_list.sort(key=lambda x: x["rate"])
    weak_kps = [k for k in kp_list if k["rate"] < 50][:10]
    strong_kps = [k for k in kp_list if k["rate"] >= 70][:5]
    class_avg_rate = round(sum(k["rate"] for k in kp_list) / len(kp_list)) if kp_list else 0

    if not weak_kps:
        weak_kps = kp_list[:6]

    course_name = Course.objects.filter(neo4j_course_id=course_id).first()
    course_name = course_name.name if course_name else course_id
    class_name = classroom_id if classroom_id else "所有学生"

    from .llm_client import llm_client, build_teacher_video_prompt
    if not llm_client.is_configured:
        return JsonResponse({"error": "LLM未配置"}, status=503)

    slide_count = min(max(len(weak_kps) + 1, 6), 15)
    messages = build_teacher_video_prompt(course_name, class_name, weak_kps, strong_kps, class_avg_rate, slide_count=slide_count)
    result = llm_client.chat(messages, temperature=0.6, max_tokens=8000, timeout=120)
    if "error" in result:
        return JsonResponse({"error": result["error"]}, status=500)

    raw = result["content"]
    data = _extract_json_from_text(raw)
    if not data:
        return JsonResponse({"error": "AI返回格式异常"}, status=500)

    slides = data.get("slides", [])
    video_title = data.get("title", course_name)

    pptx_bytes = generate_pptx_bytes(video_title, slides)
    response = HttpResponse(pptx_bytes, content_type='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    response['Content-Disposition'] = f'attachment; filename="{video_title}.pptx"'
    return response


@login_required
def study_activity(request):
    """图谱AI智能研习右侧面板：近7天学习统计折线 + 最近学习记录列表"""
    from datetime import timedelta

    today = timezone.now().date()
    days = [(today - timedelta(days=i)) for i in range(6, -1, -1)]  # 近7天，早→晚
    labels = [d.strftime('%m-%d') for d in days]

    # 每日专注时长（分钟）
    focus_by_day = {}
    sessions = list(FocusSession.objects.filter(user=request.user, start_time__date__gte=days[0]).order_by('-start_time'))
    for s in sessions:
        key = s.start_time.date()
        focus_by_day[key] = focus_by_day.get(key, 0) + s.duration_minutes()
    focus_series = [focus_by_day.get(d, 0) for d in days]

    # 每日掌握知识点数
    mastery_by_day = {}
    mastered = list(StudentMastery.objects.filter(user=request.user, mastered_at__date__gte=days[0]))
    for m in mastered:
        key = m.mastered_at.date()
        mastery_by_day[key] = mastery_by_day.get(key, 0) + 1
    mastery_series = [mastery_by_day.get(d, 0) for d in days]

    # 每日练习/问答次数（以 AI 回复作为一次练习的代理）
    practice_by_day = {}
    chats = list(ChatMessage.objects.filter(user=request.user, role='assistant', created_at__date__gte=days[0]))
    for c in chats:
        key = c.created_at.date()
        practice_by_day[key] = practice_by_day.get(key, 0) + 1
    practice_series = [practice_by_day.get(d, 0) for d in days]

    # 最近学习记录：专注 / 掌握 / 练习 三类合并，按时间倒序取最近 8 条
    recent = []
    for s in sessions[:8]:
        recent.append({"type": "专注", "icon": "⏱", "text": "专注学习 %d 分钟" % s.duration_minutes(), "time": _format_dt(s.start_time)})
    for m in StudentMastery.objects.filter(user=request.user).order_by('-mastered_at')[:8]:
        recent.append({"type": "掌握", "icon": "🎯", "text": "掌握知识点 %s" % m.kp_id, "time": _format_dt(m.mastered_at)})
    for c in ChatMessage.objects.filter(user=request.user, role='assistant').order_by('-created_at')[:8]:
        recent.append({"type": "练习", "icon": "📝", "text": "完成一次练习 / 问答", "time": _format_dt(c.created_at)})
    recent.sort(key=lambda x: x["time"] or "", reverse=True)
    recent = recent[:4]

    return JsonResponse({
        "chart": {
            "labels": labels,
            "focus": focus_series,
            "mastery": mastery_series,
            "practice": practice_series,
        },
        "recent": recent,
    })