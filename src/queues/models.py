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


class QueueAction(models.TextChoices):
    JOIN = "join", "加入排队"
    CANCEL = "cancel", "取消排队"
    CALL = "call", "叫号"
    CONFIRM = "confirm", "确认使用"
    NO_SHOW = "no-show", "过号"
    PAUSE_CALL = "pause-call", "下线暂停叫号"
    HOLD = "hold", "检修保位"
    RESUME = "resume", "恢复排队"
    HOLD_EXPIRED = "hold-expired", "检修保位到期"
    FAULT_TERMINATE = "fault-terminate", "因故障终止使用"
    RELEASE = "release", "腾空结束使用"
    FINISH_USE = "finish-use", "使用到期"
    ROOM_CLOSED = "room-closed", "停运清队"
    TRANSFER = "transfer", "调队"


class QueueEntry(models.Model):
    QUEUED_STATES = (QueueState.WAITING, QueueState.CALLED)
    # 页面统计展示用：等待、已叫号与检修保位；容量与候排逻辑仍按 QUEUED_STATES。
    DISPLAY_STATES = (*QUEUED_STATES, QueueState.HELD)
    ACTIVE_STATES = (*QUEUED_STATES, QueueState.IN_USE, QueueState.HELD)
    RESERVED_STATES = (QueueState.CALLED, QueueState.IN_USE)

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
    # 使用中的记录持有设备资格；使用到期后由系统自动结束并释放。
    reserved_device_id = models.GeneratedField(
        expression=Case(When(state__in=RESERVED_STATES, then=F("device_id"))),
        output_field=models.UUIDField(),
        db_persist=True,
        null=True,
    )
    call_id = models.UUIDField(null=True, editable=False)
    confirm_by = models.DateTimeField(null=True)
    use_until = models.DateTimeField(null=True)
    held_until = models.DateTimeField(null=True)
    remaining_confirmation = models.DurationField(null=True)
    queued_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["active_student_id"], name="uq_queue_active_student"),
            models.UniqueConstraint(fields=["reserved_device_id"], name="uq_queue_reserved_device"),
            models.CheckConstraint(condition=Q(state__in=QueueState.values), name="ck_queue_state"),
        ]
        indexes = [
            models.Index(fields=["device", "state", "queued_at", "id"], name="ix_queue_device_rank"),
        ]


class QueueOperation(models.Model):
    entry = models.ForeignKey(QueueEntry, on_delete=models.PROTECT, related_name="operations")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    action = models.CharField(max_length=16, choices=QueueAction)
    previous_state = models.CharField(max_length=16, choices=QueueState, blank=True)
    next_state = models.CharField(max_length=16, choices=QueueState)
    # 仅调队填写。记录所属设备的前后值，调出与调入双方的设备审计页据此查到同一次调队。
    previous_device = models.ForeignKey(
        "inventory.Device", on_delete=models.PROTECT, null=True, related_name="+"
    )
    next_device = models.ForeignKey(
        "inventory.Device", on_delete=models.PROTECT, null=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)


class QueueNotification(models.Model):
    # 每次转换最多产生一条消息，收件人固定为该排队记录的学生。
    operation = models.OneToOneField(QueueOperation, on_delete=models.PROTECT)
    message = models.TextField()

    @classmethod
    def for_student(cls, student):
        return cls.objects.filter(operation__entry__student=student)

    @classmethod
    def unread_count(cls, student):
        return cls.for_student(student).filter(receipt__isnull=True).count()


class QueueNotificationReceipt(models.Model):
    notification = models.OneToOneField(
        QueueNotification, on_delete=models.PROTECT, primary_key=True, related_name="receipt"
    )
    read_at = models.DateTimeField(auto_now_add=True)
