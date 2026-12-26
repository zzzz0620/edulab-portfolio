"""教师与管理员访问控制，供各业务视图复用。"""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


# -------------------------- 权限装饰器 --------------------------
def teacher_required(view_func):
    """需要教师或管理员角色 + 已审核"""
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        profile = request.user.userprofile
        if profile.role in ['teacher', 'admin'] and profile.is_approved:
            return view_func(request, *args, **kwargs)
        messages.error(request, '你没有权限访问教师端~ 仅教师和管理员可以进入哦')
        return redirect('student')
    return wrapper


def admin_required(view_func):
    """需要管理员角色"""
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        profile = request.user.userprofile
        if profile.role == 'admin' and profile.is_approved:
            return view_func(request, *args, **kwargs)
        messages.error(request, '你没有权限执行此操作~')
        return redirect('index')
    return wrapper
