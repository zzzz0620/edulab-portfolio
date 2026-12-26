"""接口中使用的日期显示格式。"""

from django.utils import timezone


def _format_dt(dt):
    if not dt:
        return None
    try:
        return timezone.localtime(dt).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return dt.strftime("%Y-%m-%d %H:%M")
