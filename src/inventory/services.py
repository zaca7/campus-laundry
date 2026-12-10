from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.roles import Role, get_role
from queues.models import QueueState
from queues.services import (
    advance_locked_queue,
    hold_queue_for_maintenance,
    release_occupancy,
    restore_held_queue,
    suspend_call_for_offline,
)

from .forms import QueueTimingForm
from .models import (
    BuildingManagerAssignment,
    Device,
    DeviceAction,
    DeviceOperation,
    DeviceState,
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

    devices = Device.objects.select_related("room")
    assignments = BuildingManagerAssignment.objects.all()
    if lock:
        devices = devices.select_for_update(of=("self",))
        assignments = assignments.select_for_update()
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
