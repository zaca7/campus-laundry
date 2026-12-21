"""登录失败节流：SEC-REQ-02 / T-01 的对策实现。

同账号连续 5 次失败（自最近一次成功或解锁以来）暂停登录 10 分钟，
锁定期间不执行 authenticate，新建登录会话数为 0；第 5 次失败后
满 10 分钟自动解除。计数落库，Gunicorn 多 worker 之间共享。
"""
from datetime import timedelta

from django.db import transaction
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


@transaction.atomic
def record_login_attempt(username, *, user, source_ip, succeeded, locked_out=False):
    triggers_lock = False
    if not succeeded and not locked_out:
        # 成功登录与上一轮第 5 次失败都是计数边界。拦截记录不参与计数。
        attempts = LoginAttempt.objects.filter(username=username, locked_out=False)
        recent = list(attempts.select_for_update().order_by("-pk")[:LOCK_THRESHOLD - 1])
        triggers_lock = len(recent) == LOCK_THRESHOLD - 1 and all(
            not row.succeeded and not row.triggers_lock for row in recent
        )
    return LoginAttempt.objects.create(
        username=username, user=user, source_ip=source_ip, succeeded=succeeded,
        locked_out=locked_out, triggers_lock=triggers_lock, created_at=timezone.now(),
    )


def active_locks():
    return LoginAttempt.objects.filter(
        triggers_lock=True, unlocked_at__isnull=True,
        created_at__gt=timezone.now() - LOCK_WINDOW,
    )


def lockout_state(username):
    if not username:
        return False, None
    event = active_locks().filter(username=username).order_by("-pk").first()
    if event is None:
        return False, None
    return True, event.created_at + LOCK_WINDOW
