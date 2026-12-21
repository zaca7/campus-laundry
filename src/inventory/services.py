from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.roles import Role, get_role
from queues.models import QueueEntry, QueueState
from queues.services import (
    advance_locked_queue,
    clear_closed_queue,
    hold_queue_for_maintenance,
    operating_window,
    release_occupancy,
    restore_held_queue,
    suspend_call_for_offline,
)

from .forms import (
    CampusForm,
    DeviceDefaultsForm,
    LaundryRoomForm,
    BuildingForm,
    QueueTimingForm,
    RoomHoursForm,
)
from .models import (
    Building,
    Campus,
    BuildingManagerAssignment,
    ManagerAssignmentChange,
    SiteLedgerChange,
    Device,
    DeviceAction,
    DeviceDefaults,
    DeviceDefaultsChange,
    DeviceOperation,
    DeviceState,
    LaundryRoom,
    RoomHoursChange,
)


def available_device_actions(device, role):
    if role == Role.STUDENT:
        return ()
    if not device.is_online:
        return (DeviceAction.BRING_ONLINE,)
    if role == Role.LOGISTICS:
        return (DeviceAction.TAKE_OFFLINE,)

    if device.state == DeviceState.MAINTENANCE:
        return (DeviceAction.RESTORE, DeviceAction.TAKE_OFFLINE)
    if device.state == DeviceState.UNKNOWN:
        return (DeviceAction.VERIFY, DeviceAction.REPORT_FAULT, DeviceAction.TAKE_OFFLINE)
    if device.state == DeviceState.AWAITING_PICKUP:
        return (DeviceAction.CONFIRM_EMPTY, DeviceAction.REPORT_FAULT, DeviceAction.TAKE_OFFLINE)
    return (DeviceAction.REPORT_FAULT, DeviceAction.TAKE_OFFLINE)


def managed_device(user, role, device_id, *, lock=False):
    if role == Role.STUDENT:
        raise PermissionDenied

    devices = Device.objects.all()
    assignments = BuildingManagerAssignment.objects.all()
    if lock:
        devices = devices.select_for_update()
        assignments = assignments.select_for_update()
    else:
        devices = devices.select_related("room")
    if role == Role.LOGISTICS:
        return get_object_or_404(devices, pk=device_id)

    device = devices.filter(pk=device_id).first()
    if device is None or not assignments.filter(building_id=device.room.building_id, user=user).exists():
        raise PermissionDenied
    return device


@transaction.atomic
def operate_device(user, device_id, action):
    role = get_role(user)
    if role == Role.LOGISTICS and action not in (DeviceAction.TAKE_OFFLINE, DeviceAction.BRING_ONLINE):
        raise PermissionDenied

    device = managed_device(user, role, device_id, lock=True)
    if action not in available_device_actions(device, role):
        return False

    now = timezone.now()
    if action == DeviceAction.TAKE_OFFLINE:
        suspend_call_for_offline(device, user, now)
        device.change_status(action, user, state=device.state, is_online=False)
    elif action == DeviceAction.BRING_ONLINE:
        device.change_status(action, user, state=DeviceState.UNKNOWN, is_online=True)
    elif action == DeviceAction.REPORT_FAULT:
        hold_queue_for_maintenance(device, user, now)
        device.change_status(action, user, state=DeviceState.MAINTENANCE)
    else:
        if action == DeviceAction.VERIFY and device.queue_entries.filter(
            state=QueueState.IN_USE, use_until__gt=now
        ).exists():
            return False
        if action in (DeviceAction.CONFIRM_EMPTY, DeviceAction.VERIFY):
            release_occupancy(device, user)
        if action in (DeviceAction.RESTORE, DeviceAction.VERIFY):
            restore_held_queue(device, user, now)
        device.change_status(action, user, state=DeviceState.IDLE)
        advance_locked_queue(device, now)
    return True


@transaction.atomic
def update_queue_timing(user, device_id, data):
    role = get_role(user)
    if role != Role.BUILDING_MANAGER:
        raise PermissionDenied
    device = managed_device(user, role, device_id, lock=True)
    fields = QueueTimingForm.Meta.fields
    previous_timing = {field: getattr(device, field) for field in fields}
    form = QueueTimingForm(data, instance=device)
    if form.is_valid() and form.has_changed():
        device.save(update_fields=[*fields, "updated_at"])
        DeviceOperation.objects.create(
            device=device,
            actor=user,
            action=DeviceAction.QUEUE_TIMING,
            previous_state=device.state,
            next_state=device.state,
            was_online=device.is_online,
            is_online=device.is_online,
            previous_timing=previous_timing,
            next_timing={field: form.cleaned_data[field] for field in fields},
        )
    return form


def managed_rooms(user, role):
    if role not in (Role.LOGISTICS, Role.BUILDING_MANAGER):
        raise PermissionDenied

    rooms = LaundryRoom.objects.select_related("building__campus").order_by(
        "building__campus__code", "building__code", "code"
    )
    if role == Role.BUILDING_MANAGER:
        rooms = rooms.filter(building__manager_assignments__user=user)
    return rooms


def managed_room(user, role, room_id, *, lock=False):
    rooms = managed_rooms(user, role)
    if lock:
        rooms = rooms.select_for_update(of=("self",))
    if role == Role.LOGISTICS:
        return get_object_or_404(rooms, pk=room_id)
    room = rooms.filter(pk=room_id).first()
    if room is None:
        raise PermissionDenied
    return room


@transaction.atomic
def update_room_hours(user, room_id, data):
    role = get_role(user)
    room = managed_room(user, role, room_id, lock=True)
    form = RoomHoursForm(data, room=room)
    if not form.is_valid():
        return room, form
    previous_hours = (room.opens_at, room.closes_at)
    hours = (form.cleaned_data["opens_at"], form.cleaned_data["closes_at"])
    if hours == previous_hours:
        return room, form

    # 时段写入须等本房的设备行锁到齐。排队服务加锁设备后读取所属洗衣房。
    devices = list(room.devices.select_for_update().order_by("pk"))
    if role == Role.BUILDING_MANAGER and not BuildingManagerAssignment.objects.select_for_update().filter(
        building_id=room.building_id, user=user,
    ).exists():
        raise PermissionDenied

    now = timezone.now()
    local_now = timezone.localtime(now)
    was_open, _ = operating_window(room, local_now)
    for device in devices:
        clear_closed_queue(device, now)

    room.opens_at, room.closes_at = hours
    room.hours_changed_at = now
    room.save(update_fields=["opens_at", "closes_at", "hours_changed_at", "updated_at"])

    is_open, closes_at = operating_window(room, local_now)
    if was_open and not is_open:
        for device in devices:
            clear_closed_queue(device, now, closing_now=True)
    elif closes_at is not None:
        # 已发出的叫号也须在当前时段内确认。
        QueueEntry.objects.filter(
            device_id__in=[device.pk for device in devices],
            state=QueueState.CALLED,
            confirm_by__gt=closes_at,
        ).update(confirm_by=closes_at, updated_at=now)

    RoomHoursChange.objects.create(
        room=room,
        actor=user,
        previous_opens_at=previous_hours[0],
        previous_closes_at=previous_hours[1],
        opens_at=room.opens_at,
        closes_at=room.closes_at,
        changed_at=now,
    )
    return room, form


@transaction.atomic
def assign_building_manager(user, building_id, manager_id):
    if get_role(user) != Role.LOGISTICS:
        raise PermissionDenied
    building = get_object_or_404(Building, pk=building_id)
    manager = get_object_or_404(
        get_user_model().objects.filter(groups__name=Role.BUILDING_MANAGER.value),
        pk=manager_id,
    )
    assignment, created = BuildingManagerAssignment.objects.get_or_create(user=manager, building=building)
    if created:
        ManagerAssignmentChange.objects.create(
            operator=user, manager=manager, building=building,
            action=ManagerAssignmentChange.Action.GRANT,
        )
    return assignment, created


@transaction.atomic
def remove_building_manager(user, assignment_id):
    if get_role(user) != Role.LOGISTICS:
        raise PermissionDenied
    assignment = get_object_or_404(
        BuildingManagerAssignment.objects.select_for_update(), pk=assignment_id
    )
    assignment.delete()
    ManagerAssignmentChange.objects.create(
        operator=user, manager_id=assignment.user_id, building_id=assignment.building_id,
        action=ManagerAssignmentChange.Action.REVOKE,
    )


def current_device_defaults():
    defaults, _ = DeviceDefaults.objects.get_or_create(pk=1)
    return defaults


def apply_device_defaults(device):
    defaults = current_device_defaults()
    for field in DeviceDefaultsForm.Meta.fields:
        setattr(device, field, getattr(defaults, field))


@transaction.atomic
def update_device_defaults(user, data):
    if get_role(user) != Role.LOGISTICS:
        raise PermissionDenied
    defaults, _ = DeviceDefaults.objects.select_for_update().get_or_create(pk=1)
    fields = DeviceDefaultsForm.Meta.fields
    previous = {field: getattr(defaults, field) for field in fields}
    form = DeviceDefaultsForm(data, instance=defaults)
    if form.is_valid() and form.has_changed():
        defaults.save(update_fields=[*fields, "updated_at"])
        DeviceDefaultsChange.objects.create(
            actor=user,
            previous_confirm_seconds=previous["confirm_seconds"],
            confirm_seconds=defaults.confirm_seconds,
            previous_expected_usage_seconds=previous["expected_usage_seconds"],
            expected_usage_seconds=defaults.expected_usage_seconds,
            previous_maintenance_seconds=previous["maintenance_seconds"],
            maintenance_seconds=defaults.maintenance_seconds,
            previous_queue_limit=previous["queue_limit"],
            queue_limit=defaults.queue_limit,
            changed_at=timezone.now(),
        )
    return defaults, form


LEDGER_KINDS = {
    "campus": (Campus, CampusForm),
    "building": (Building, BuildingForm),
    "room": (LaundryRoom, LaundryRoomForm),
}


def ledger_snapshot(instance):
    """台账行快照：code/name 加上级主键，供审计 before/after 与楼栋过滤。"""
    parent = getattr(instance, "campus_id", None) or getattr(instance, "building_id", None)
    return {"code": instance.code, "name": instance.name, "parent": str(parent) if parent else None}


def ledger_building_scope(instance):
    """审计可见性的楼栋维度：楼栋取自身，洗衣房取所属楼栋，园区为 None。"""
    if isinstance(instance, Building):
        return instance.pk
    return getattr(instance, "building_id", None)


@transaction.atomic
def save_ledger_entry(user, *, kind, entry_id=None, data):
    """后勤新建或修改园区/楼栋/洗衣房，同一事务写台账审计（#53）。

    before/after 快照与审计同事务写入（SEC-REQ-11），审计写入失败时
    整条变更回滚；编辑无变化、校验失败或越权时台账不变且不新增审计。
    """
    if get_role(user) != Role.LOGISTICS:
        raise PermissionDenied
    model, form_class = LEDGER_KINDS[kind]
    # 编辑时在读取改前快照之前锁行，避免并发提交共用过期的改前值。
    instance = get_object_or_404(model.objects.select_for_update(), pk=entry_id) if entry_id else None
    # ModelForm 校验会把清洗后的值写回 instance，快照须在校验前留存
    before = ledger_snapshot(instance) if instance else None
    old_scope = ledger_building_scope(instance) if instance else None
    form = form_class(data, instance=instance)
    if not form.is_valid():
        return form
    if instance and before == ledger_snapshot(form.instance):
        return form
    try:
        saved = form.save()
    except IntegrityError:
        form.add_error(None, "代码重复或所属场地已变化，请核对后重试。")
        return form
    SiteLedgerChange.objects.create(
        operator=user,
        target=kind,
        action=SiteLedgerChange.Action.UPDATE if entry_id else SiteLedgerChange.Action.CREATE,
        object_id=saved.pk,
        before=before,
        after=ledger_snapshot(saved),
        old_building_id=old_scope,
        new_building_id=ledger_building_scope(saved),
    )
    return form
