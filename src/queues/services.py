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
from inventory.models import BuildingManagerAssignment, Device, DeviceAction, DeviceState

from .models import QueueAction, QueueEntry, QueueNotification, QueueOperation, QueueState

STAFF_ROLES = (Role.LOGISTICS, Role.BUILDING_MANAGER)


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
    if device.state not in (DeviceState.IDLE, DeviceState.IN_USE):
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
    if entry.state not in (QueueState.WAITING, QueueState.HELD):
        return None

    earlier_in_line = Q(queued_at__lt=entry.queued_at) | Q(
        queued_at=entry.queued_at, pk__lt=entry.pk
    )
    return entry.device.queue_entries.filter(
        Q(state=QueueState.CALLED)
        | (Q(state__in=(QueueState.WAITING, QueueState.HELD)) & earlier_in_line)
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
        # 与营业时段更新、人工调队使用相同的设备加锁顺序。
        devices = (
            Device.objects.select_for_update()
            .filter(pk__in=(device_id, previous_device_id)).order_by("pk")
        )
        locked_devices = {device.pk: device for device in devices}
        device = locked_devices.get(device_id)
        if device is None or not device.is_online:
            raise Http404

        now = timezone.now()
        # 停运清队任务漏跑时，换设备入队也先结算旧设备上的候排记录（F-22）。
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


def _transition(entry, action, state, *, actor=None, occurred_at=None, device=None, **fields):
    previous_state, previous_device_id = entry.state, entry.device_id
    entry.state = state
    deadlines = dict.fromkeys(
        ("call_id", "confirm_by", "use_until", "held_until", "remaining_confirmation")
    )
    deadlines.update(fields)
    for field, value in deadlines.items():
        setattr(entry, field, value)
    changed = ["state", "updated_at", *deadlines]
    if device is not None:
        entry.device = device
        changed.append("device")
    entry.save(update_fields=changed)
    return QueueOperation.objects.create(
        entry=entry, actor=actor, action=action, previous_state=previous_state, next_state=state,
        # 只有调队改变记录所属设备，其余动作的前后设备留空。
        previous_device_id=previous_device_id if device is not None else None,
        next_device_id=device.pk if device is not None else None,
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

        # 关门时仍在检修保位的记录，从恢复之时起重新计入候排。开门后调入的记录同理：
        # 它保留最初的创建时间，但进入本洗衣房发生在关门之后。
        rejoined_after_close = QueueOperation.objects.filter(
            entry_id=OuterRef("pk"),
            action__in=(QueueAction.RESUME, QueueAction.TRANSFER),
            created_at__gte=closed_at,
        )
        entries = entries.filter(created_at__lt=closed_at).filter(~Exists(rejoined_after_close))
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


def _finish_use(device, entry, now):
    """使用到期：结束使用资格并通知本人取衣。"""
    operation = _transition(entry, QueueAction.FINISH_USE, QueueState.COMPLETED, occurred_at=now)
    _notify(device, operation, "使用时间已到，衣物已洗完，请及时取走。设备已恢复可用。")
    return operation


def advance_locked_queue(device, now):
    """在设备行锁内处理到期记录，并在满足条件时叫号。"""
    _expire_holds(device, now)
    _settle_waiting_queue(device, now)

    reservation = device.queue_entries.filter(state__in=QueueEntry.RESERVED_STATES).first()
    if reservation is not None:
        if (
            reservation.state == QueueState.IN_USE
            and reservation.use_until is not None
            and now >= reservation.use_until
        ):
            _finish_use(device, reservation, now)
            # 常规为 IN_USE → IDLE；兼容旧版遗留的 AWAITING_PICKUP 设备一并释放。
            if device.state in (DeviceState.IN_USE, DeviceState.AWAITING_PICKUP):
                device.change_status(DeviceAction.FINISH_USE, None, state=DeviceState.IDLE)
        else:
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


def transfer_queue(operator, entry_id, target_device_id):
    """人工调队：把等待中的记录排到目标设备队尾。FR-09 / SEC-REQ-03、11 / T-06。

    仅处理等待中的记录。到号、使用中持有设备资格，检修保位按原序等待恢复，均不调。
    目标须满足入队条件（在线、营业中、可排队状态、队列未满）。成功返回 None，
    记录不合条件时返回原因，越权抛出 403 且不写入任何数据。
    """
    role = get_role(operator)
    if role not in STAFF_ROLES:
        raise PermissionDenied

    with transaction.atomic():
        reference = get_object_or_404(
            QueueEntry.objects.only("student_id", "device_id"), pk=entry_id
        )
        # 与入队、取消、确认一致，先锁学生再锁设备。调队是唯一改写记录所属设备的动作，
        # 与该学生的其他操作按同一把学生锁串行，它们在锁下读到的所属设备不会中途失效。
        get_user_model().objects.select_for_update().get(pk=reference.student_id)
        # 两台设备按主键顺序加锁，对向调队不会互相等待。
        devices = {
            device.pk: device
            for device in Device.objects.select_for_update()
            .filter(pk__in=(reference.device_id, target_device_id))
            .order_by("pk")
        }
        source, target = devices[reference.device_id], devices.get(target_device_id)
        if target is None:
            if role == Role.LOGISTICS:
                raise Http404
            raise PermissionDenied
        if role == Role.BUILDING_MANAGER:
            # 管理员只能在本楼调队：调出与调入两端的设备须同时属于授权楼栋。
            buildings = {source.room.building_id, target.room.building_id}
            assigned = set(
                BuildingManagerAssignment.objects.select_for_update()
                .filter(user=operator, building_id__in=buildings)
                .values_list("building_id", flat=True)
            )
            if not buildings <= assigned:
                raise PermissionDenied

        entry = get_object_or_404(QueueEntry.objects.select_for_update(), pk=entry_id)
        if entry.device_id != reference.device_id:
            # 加锁前读到的原设备已过时：记录刚被另一次调队移走，不基于旧设备继续处理。
            return "这条记录刚被调队，请刷新后重试。"
        if entry.device_id == target.pk:
            return "这条记录已在该设备排队。"
        now = timezone.now()
        # 与取消一致：先结算原设备的到期记录，记录若已被清队则不再调队。
        _settle_waiting_queue(source, now)
        entry.refresh_from_db(fields=["state"])
        if entry.state != QueueState.WAITING:
            return "这条记录已不在等待状态，不能调队。"

        _settle_waiting_queue(target, now)
        queued = target.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES)
        reason = "设备已下线。" if not target.is_online else join_block_reason(
            target, queued.count(), timezone.localtime(now)
        )
        if reason:
            return f"不能调入 {target.asset_tag} · {target.name}：{reason}"

        # 排到目标队尾，不携带原设备的排位与剩余确认时间。
        tail = _tail_time(queued)
        operation = _transition(
            entry, QueueAction.TRANSFER, QueueState.WAITING, actor=operator, device=target,
            queued_at=_after_tail(now, tail) if tail is not None else now,
        )
        _notify(
            target, operation,
            f"工作人员已将你的排队从 {source.asset_tag} · {source.name} 调至本设备，"
            f"当前排位第 {people_ahead(entry) + 1} 位。请到上述地点排队并留意叫号。"
        )
