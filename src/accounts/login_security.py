"""登录失败节流：SEC-REQ-02 / T-01 的对策实现。

同账号连续 5 次失败（自最近一次成功以来）暂停登录 10 分钟，
锁定期间不执行 authenticate，新建登录会话数为 0；第 5 次失败后
满 10 分钟自动解除。计数落库，Gunicorn 多 worker 之间共享。
"""
from datetime import timedelta

from django.utils import timezone

from .models import LoginAttempt

LOCK_THRESHOLD = 5
LOCK_WINDOW = timedelta(minutes=10)


def source_ip_from_request(request):
    """ECS 经 Nginx 反代进入，优先取 X-Forwarded-For 的首个地址。"""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def record_login_attempt(username, *, user, source_ip, succeeded, locked_out=False):
    return LoginAttempt.objects.create(
        username=username,
        user=user,
        source_ip=source_ip,
        succeeded=succeeded,
        locked_out=locked_out,
        created_at=timezone.now(),
    )


def lockout_state(username):
    """返回 (是否锁定, 限制解除时刻)。连续失败指自最近一次成功以来的失败。"""
    if not username:
        return False, None
    last_success = (
        LoginAttempt.objects.filter(username=username, succeeded=True)
        .order_by("-created_at")
        .first()
    )
    failures = LoginAttempt.objects.filter(
        username=username, succeeded=False, locked_out=False
    ).order_by("-created_at")
    if last_success is not None:
        failures = failures.filter(created_at__gt=last_success.created_at)
    recent = list(failures[:LOCK_THRESHOLD])
    if len(recent) < LOCK_THRESHOLD:
        return False, None
    unlock_at = recent[0].created_at + LOCK_WINDOW
    if timezone.now() >= unlock_at:
        return False, None
    return True, unlock_at
