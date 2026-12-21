from django.conf import settings
from django.db import models
from django.utils import timezone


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
