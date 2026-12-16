from datetime import datetime, timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.roles import Role, get_role
from inventory.models import Device, DeviceAction, DeviceState

from .models import QueueAction, QueueEntry, QueueNotification, QueueOperation, QueueState


def estimated_wait(device, people_ahead):
    minutes = (people_ahead * device.expected_usage_seconds + 59) // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} 小时 {minutes} 分钟"
    if hours:
        return f"{hours} 小时"
    return f"{minutes} 分钟"


def join_block_reason(device, queue_size, local_now):
    is_open, _ = operating_window(device.room, local_now)
    if not is_open:
        opens_at = device.room.opens_at
        next_day = "今天" if local_now.time() < opens_at else "明天"
        return f"洗衣房未开放，下次开放为{next_day} {opens_at:%H:%M}。"
    if device.state not in (DeviceState.IDLE, DeviceState.IN_USE, DeviceState.AWAITING_PICKUP):
        return f"{device.get_state_display()}，暂不能排队。"
    if queue_size >= device.queue_limit:
        return f"队列已满，预计等待约 {estimated_wait(device, queue_size)}。"

    return None


def operating_window(room, local_now):
    opens_at, closes_at = room.opens_at, room.closes_at
    if opens_at is None:
        return True, None

    current_time = local_now.time()
    closing_date = local_now.date()
    if opens_at < closes_at:
        is_open = opens_at <= current_time < closes_at
    else:
        is_open = current_time >= opens_at or current_time < closes_at
        if current_time >= opens_at:
            closing_date += timedelta(days=1)
    if not is_open:
        return False, None
    return True, datetime.combine(closing_date, closes_at, tzinfo=local_now.tzinfo)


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

    device_id = Device._meta.pk.to_python(device_id)
    with transaction.atomic():
        # 学生锁串行化跨设备提交。设备锁与运维共用，串行化队列容量检查。
        get_user_model().objects.select_for_update().get(pk=student.pk)
        active_entries = QueueEntry.objects.filter(active_student_id=student.pk)
        previous_device_id = active_entries.filter(state__in=QueueEntry.QUEUED_STATES).values_list(
            "device_id", flat=True
        ).first()
        # 与营业时段更新使用相同的设备加锁顺序。
        devices = (
            Device.objects.select_for_update()
            .filter(pk__in=(device_id, previous_device_id)).order_by("pk")
        )
        locked_devices = {device.pk: device for device in devices}
        device = locked_devices.get(device_id)
        if device is None or not device.is_online:
            raise Http404

        now = timezone.now()
        previous_device = locked_devices.get(previous_device_id)
        if previous_device is not None and previous_device.pk != device.pk:
            clear_closed_queue(previous_device, now)
        _settle_waiting_queue(device, now)
        if active_entries.exists():
            return "你已有一条有效排队记录，可在「我的排队」查看。"

        queued = device.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES)
        reason = join_block_reason(device, queued.count(), timezone.localtime(now))
        if reason:
            return reason

        tail = _tail_time(queued)
        queued_at = _after_tail(now, tail) if tail is not None else now
        entry = QueueEntry.objects.create(
            student=student, device=device, queued_at=queued_at, created_at=now
        )
        QueueOperation.objects.create(
            entry=entry, actor=student, action=QueueAction.JOIN,
            next_state=QueueState.WAITING, created_at=now,
        )
        return None


def cancel_queue(student, entry_id):
    if get_role(student) != Role.STUDENT:
        raise PermissionDenied

    with transaction.atomic():
        entry = _lock_student_entry(student, entry_id)
        if entry.state != QueueState.WAITING:
            return False
        now = timezone.now()
        _settle_waiting_queue(entry.device, now)
        entry.refresh_from_db(fields=["state"])
        if entry.state != QueueState.WAITING:
            return False
        _transition(entry, QueueAction.CANCEL, QueueState.CANCELLED, actor=student)
        return True


def confirm_queue(student, entry_id, call_id):
    if get_role(student) != Role.STUDENT:
        raise PermissionDenied

    with transaction.atomic():
        entry = _lock_student_entry(student, entry_id)
        device = entry.device
        now = timezone.now()
        if (
            entry.state != QueueState.CALLED
            or entry.call_id is None
            or str(entry.call_id) != str(call_id)
            or entry.confirm_by is None
            or now >= entry.confirm_by
            or not device.is_online
            or device.state != DeviceState.IDLE
        ):
            return False
        if not operating_window(device.room, timezone.localtime(now))[0]:
            return False

        _transition(
            entry, QueueAction.CONFIRM, QueueState.IN_USE, actor=student,
            use_until=now + timedelta(seconds=device.expected_usage_seconds),
        )
        device.change_status(DeviceAction.CONFIRM_USE, student, state=DeviceState.IN_USE)
        return True


def _lock_student_entry(student, entry_id):
    # 与入队一致，先锁学生再锁设备。设备锁下重读本人记录。
    get_user_model().objects.select_for_update().get(pk=student.pk)
    entries = QueueEntry.objects.filter(student=student)
    reference = get_object_or_404(entries.only("device_id"), pk=entry_id)
    device = Device.objects.select_for_update().get(pk=reference.device_id)
    entry = get_object_or_404(entries.select_for_update(), pk=entry_id)
    entry.device = device
    return entry


def _transition(entry, action, state, *, actor=None, occurred_at=None, **fields):
    previous_state = entry.state
    entry.state = state
    deadlines = dict.fromkeys(
        ("call_id", "confirm_by", "use_until", "held_until", "remaining_confirmation")
    )
    deadlines.update(fields)
    for field, value in deadlines.items():
        setattr(entry, field, value)
    entry.save(update_fields=["state", "updated_at", *deadlines])
    return QueueOperation.objects.create(
        entry=entry, actor=actor, action=action, previous_state=previous_state, next_state=state,
        created_at=occurred_at if occurred_at is not None else timezone.now(),
    )


def _notify(device, operation, text):
    location = f"{device.room.building.name} · {device.room.name}"
    QueueNotification.objects.get_or_create(
        operation=operation,
        defaults={"message": f"{device.asset_tag} · {device.name}（{location}）。{text}"},
    )


def _tail_time(entries):
    return entries.order_by("-queued_at").values_list("queued_at", flat=True).first()


def _after_tail(now, tail):
    return max(now, tail + timedelta(microseconds=1))


def _settle_waiting_queue(device, now):
    clear_closed_queue(device, now)
    _expire_call(device, now)


def move_locked_waiting_to_tail(device, entry_id, actor):
    entry = get_object_or_404(device.queue_entries, pk=entry_id)
    if entry.state != QueueState.WAITING:
        return False
    now = timezone.now()
    _settle_waiting_queue(device, now)
    entry.refresh_from_db(fields=["state", "queued_at"])
    if entry.state != QueueState.WAITING:
        return False

    waiting = device.queue_entries.filter(state=QueueState.WAITING)
    tail = waiting.order_by("-queued_at", "-pk").first()
    if tail.pk == entry.pk:
        return False

    previous_position = people_ahead(entry) + 1
    entry.queued_at = _after_tail(now, tail.queued_at)
    entry.save(update_fields=["queued_at", "updated_at"])
    QueueOperation.objects.create(
        entry=entry, actor=actor, action=QueueAction.MOVE_TO_TAIL,
        previous_state=entry.state, next_state=entry.state, created_at=now,
        previous_position=previous_position, next_position=people_ahead(entry) + 1,
    )
    return True


def clear_closed_queue(device, now, *, closing_now=False):
    """在设备行锁内处理定时关门或改时段导致的即时停运。"""
    local_now = timezone.localtime(now)
    entries = device.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES)
    closed_at = local_now
    if not closing_now:
        room = device.room
        if room.closes_at is None:
            return
        closed_at = datetime.combine(local_now.date(), room.closes_at, tzinfo=local_now.tzinfo)
        if local_now < closed_at:
            closed_at -= timedelta(days=1)
        if room.hours_changed_at is not None and closed_at <= room.hours_changed_at:
            return

        # 关门时仍在检修保位的记录，从恢复之时起重新计入候排。
        resumed_after_close = QueueOperation.objects.filter(
            entry_id=OuterRef("pk"), action=QueueAction.RESUME, created_at__gte=closed_at
        )
        entries = entries.filter(created_at__lt=closed_at).filter(~Exists(resumed_after_close))
    for entry in entries:
        operation = _transition(
            entry, QueueAction.ROOM_CLOSED, QueueState.CANCELLED, occurred_at=now
        )
        _notify(
            device, operation,
            f"洗衣房已于 {closed_at:%Y-%m-%d %H:%M} 停止运营，本次排队已取消。请在开放时段重新排队。",
        )


def _expire_call(device, now):
    called = device.queue_entries.filter(state=QueueState.CALLED, confirm_by__lte=now).first()
    if called is None:
        return
    tail = _tail_time(device.queue_entries.filter(state=QueueState.WAITING))
    if tail is None:
        _transition(called, QueueAction.NO_SHOW, QueueState.EXPIRED)
    else:
        _transition(
            called, QueueAction.NO_SHOW, QueueState.WAITING, queued_at=_after_tail(now, tail)
        )


def _expire_holds(device, now):
    held = device.queue_entries.filter(state=QueueState.HELD, held_until__lte=now)
    for entry in held:
        operation = _transition(entry, QueueAction.HOLD_EXPIRED, QueueState.CANCELLED)
        _notify(device, operation, "检修保位已到期，排队记录已取消。需要用机时，请重新排队。")


@transaction.atomic
def advance_device_queue(device_id):
    device = Device.objects.select_for_update().get(pk=device_id)
    advance_locked_queue(device, timezone.now())


def advance_locked_queue(device, now):
    """在设备行锁内处理到期记录，并在满足条件时叫号。"""
    _expire_holds(device, now)
    _settle_waiting_queue(device, now)

    reservation = device.queue_entries.filter(state__in=QueueEntry.RESERVED_STATES).first()
    if reservation is not None:
        if (
            device.state == DeviceState.IN_USE
            and reservation.state == QueueState.IN_USE
            and reservation.use_until is not None
            and now >= reservation.use_until
        ):
            device.change_status(DeviceAction.FINISH_USE, None, state=DeviceState.AWAITING_PICKUP)
        return

    if not device.is_online or device.state != DeviceState.IDLE:
        return
    is_open, closes_at = operating_window(device.room, timezone.localtime(now))
    if not is_open:
        return

    head = device.queue_entries.filter(state=QueueState.WAITING).order_by("queued_at", "pk").first()
    if head is None:
        return
    window = head.remaining_confirmation or timedelta(seconds=device.confirm_seconds)
    confirm_by = now + window
    if closes_at is not None and confirm_by > closes_at:
        return

    operation = _transition(
        head, QueueAction.CALL, QueueState.CALLED, call_id=uuid4(), confirm_by=confirm_by
    )
    deadline = timezone.localtime(confirm_by)
    _notify(device, operation, f"已轮到你，请在 {deadline:%Y-%m-%d %H:%M:%S} 前确认使用。")


def suspend_call_for_offline(device, actor, now):
    _settle_waiting_queue(device, now)
    entry = device.queue_entries.filter(state=QueueState.CALLED).first()
    if entry is not None:
        remaining = entry.confirm_by - now if entry.confirm_by is not None else None
        _transition(
            entry, QueueAction.PAUSE_CALL, QueueState.WAITING, actor=actor,
            remaining_confirmation=remaining,
        )


def hold_queue_for_maintenance(device, actor, now):
    _settle_waiting_queue(device, now)
    _expire_holds(device, now)
    held_until = now + timedelta(seconds=device.maintenance_seconds)
    entries = device.queue_entries.filter(state__in=(*QueueEntry.QUEUED_STATES, QueueState.IN_USE))
    for entry in entries:
        if entry.state == QueueState.IN_USE:
            operation = _transition(
                entry, QueueAction.FAULT_TERMINATE, QueueState.FAULT_TERMINATED, actor=actor
            )
            _notify(device, operation, "设备开始检修，本次使用因故障终止。如需继续使用，请选择其他设备重新排队。")
        else:
            remaining = entry.remaining_confirmation
            if entry.confirm_by is not None:
                remaining = entry.confirm_by - now
            operation = _transition(
                entry, QueueAction.HOLD, QueueState.HELD, actor=actor,
                held_until=held_until, remaining_confirmation=remaining,
            )
            local_deadline = timezone.localtime(held_until)
            _notify(
                device, operation,
                f"设备开始检修，排队位置保留至 {local_deadline:%Y-%m-%d %H:%M:%S}。请留意恢复后的叫号。",
            )


def restore_held_queue(device, actor, now):
    _expire_holds(device, now)
    for entry in device.queue_entries.filter(state=QueueState.HELD):
        _transition(
            entry, QueueAction.RESUME, QueueState.WAITING, actor=actor, occurred_at=now,
            remaining_confirmation=entry.remaining_confirmation,
        )


def release_occupancy(device, actor):
    entry = device.queue_entries.filter(state=QueueState.IN_USE).first()
    if entry is not None:
        _transition(entry, QueueAction.RELEASE, QueueState.COMPLETED, actor=actor)
