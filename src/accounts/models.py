from django.conf import settings
from django.db import models
from django.utils import timezone

from .roles import Role


class LoginAttempt(models.Model):
    """登录尝试留痕：SEC-REQ-02 节流计数与审计的数据源。

    落库而非缓存：Gunicorn 多 worker 下进程内缓存不共享，节流会失效。
    locked_out 标记的是被节流拦下的尝试——留痕可见，但不参与计数，
    否则攻击者持续重试会不断刷新锁定窗口。
    """

    username = models.CharField(max_length=150)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    source_ip = models.GenericIPAddressField(null=True, blank=True)
    succeeded = models.BooleanField(default=False)
    locked_out = models.BooleanField(default=False)
    triggers_lock = models.BooleanField(default=False)
    unlocked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    unlocked_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        indexes = [
            models.Index(
                fields=["username", "created_at"], name="ix_login_attempt_user_time"
            ),
        ]

    def __str__(self):
        return f"{self.username} · {'成功' if self.succeeded else '失败'}"


class AccountChange(models.Model):
    """后勤新建楼栋管理员/学生账号或重置其初始口令的审计记录。

    只记录操作者、目标账号、动作、角色与时刻；口令哈希只在用户表，
    审计表不保存任何形式的口令或哈希。
    """

    class Action(models.TextChoices):
        CREATE = "create", "新建账号"
        RESET_PASSWORD = "reset-password", "重置口令"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    role = models.CharField(max_length=20, choices=Role.choices)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_action_display()} · {self.target.get_username()}"
