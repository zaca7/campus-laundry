from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import Case, F, Q, When
from django.utils import timezone


class QueueState(models.TextChoices):
    WAITING = "WAITING", "排队中"
    CALLED = "CALLED", "已叫号待确认"
    IN_USE = "IN_USE", "使用中"
    HELD = "HELD", "检修保位"
    CANCELLED = "CANCELLED", "已取消"
    COMPLETED = "COMPLETED", "已完成"
    EXPIRED = "EXPIRED", "过号结束"
    FAULT_TERMINATED = "FAULT_TERMINATED", "因故障终止"


class QueueEntry(models.Model):
    QUEUED_STATES = (QueueState.WAITING, QueueState.CALLED)
    ACTIVE_STATES = (*QUEUED_STATES, QueueState.IN_USE, QueueState.HELD)

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="laundry_queue_entries"
    )
    device = models.ForeignKey("inventory.Device", on_delete=models.PROTECT, related_name="queue_entries")
    state = models.CharField(max_length=16, choices=QueueState, default=QueueState.WAITING)
    # 终态生成 NULL，释放名额并保留历史。同一学生的非 NULL 值由数据库去重。
    active_student_id = models.GeneratedField(
        expression=Case(When(state__in=ACTIVE_STATES, then=F("student_id"))),
        output_field=models.BigIntegerField(),
        db_persist=True,
        null=True,
    )
    queued_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["active_student_id"], name="uq_queue_active_student"),
            models.CheckConstraint(condition=Q(state__in=QueueState.values), name="ck_queue_state"),
        ]
        indexes = [
            models.Index(fields=["device", "state", "queued_at", "id"], name="ix_queue_device_rank"),
        ]
