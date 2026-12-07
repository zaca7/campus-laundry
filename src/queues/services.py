from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.roles import Role, get_role
from inventory.models import Device, DeviceState

from .models import QueueEntry, QueueState


def estimated_wait(device, people_ahead):
    minutes = (people_ahead * device.expected_usage_seconds + 59) // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} 小时 {minutes} 分钟"
    if hours:
        return f"{hours} 小时"
    return f"{minutes} 分钟"


def join_block_reason(device, queue_size, local_now):
    if device.state not in (DeviceState.IDLE, DeviceState.IN_USE, DeviceState.AWAITING_PICKUP):
        return f"{device.get_state_display()}，暂不能排队。"
    if queue_size >= device.queue_limit:
        return f"队列已满，预计等待约 {estimated_wait(device, queue_size)}。"

    opens_at, closes_at = device.room.opens_at, device.room.closes_at
    if opens_at is None:
        return None
    current_time = local_now.time()
    if opens_at < closes_at:
        if opens_at <= current_time < closes_at:
            return None
    elif current_time >= opens_at or current_time < closes_at:
        return None

    next_day = "今天" if current_time < opens_at else "明天"
    return f"洗衣房未开放，下次开放为{next_day} {opens_at:%H:%M}。"


def people_ahead(entry):
    if entry.state == QueueState.CALLED:
        return 0
    if entry.state != QueueState.WAITING:
        return None

    earlier_in_line = Q(queued_at__lt=entry.queued_at) | Q(
        queued_at=entry.queued_at, pk__lt=entry.pk
    )
    return entry.device.queue_entries.filter(
        Q(state=QueueState.CALLED) | (Q(state=QueueState.WAITING) & earlier_in_line)
    ).count()


def join_queue(student, device_id):
    if get_role(student) != Role.STUDENT:
        raise PermissionDenied

    with transaction.atomic():
        # 学生锁串行化跨设备提交。设备锁与运维共用，串行化队列容量检查。
        get_user_model().objects.select_for_update().get(pk=student.pk)
        device = get_object_or_404(
            Device.objects.select_related("room").select_for_update(), pk=device_id, is_online=True
        )
        if QueueEntry.objects.filter(active_student_id=student.pk).exists():
            return "你已有一条有效排队记录，可在「我的排队」查看。"

        queue_size = device.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES).count()
        reason = join_block_reason(device, queue_size, timezone.localtime())
        if reason:
            return reason

        QueueEntry.objects.create(student=student, device=device)
        return None


def cancel_queue(student, entry_id):
    if get_role(student) != Role.STUDENT:
        raise PermissionDenied

    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=student.pk)
        entries = QueueEntry.objects.filter(student=student)
        entry = get_object_or_404(entries.only("device_id"), pk=entry_id)
        Device.objects.select_for_update().get(pk=entry.device_id)
        entry = get_object_or_404(entries.select_for_update(), pk=entry_id)
        if entry.state != QueueState.WAITING:
            return False

        entry.state = QueueState.CANCELLED
        entry.save(update_fields=["state", "updated_at"])
        return True
