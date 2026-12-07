from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404

from accounts.roles import Role, get_role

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
    return (DeviceAction.REPORT_FAULT, DeviceAction.TAKE_OFFLINE)


@transaction.atomic
def operate_device(user, device_id, action):
    role = get_role(user)
    if role == Role.STUDENT or (
        role == Role.LOGISTICS
        and action not in (DeviceAction.TAKE_OFFLINE, DeviceAction.BRING_ONLINE)
    ):
        raise PermissionDenied

    devices = Device.objects.select_related("room").select_for_update()
    if role == Role.BUILDING_MANAGER:
        device = devices.filter(pk=device_id).first()
        if device is None:
            raise PermissionDenied
        assignments = BuildingManagerAssignment.objects.select_for_update()
        if not assignments.filter(building_id=device.room.building_id, user=user).exists():
            raise PermissionDenied
    else:
        device = get_object_or_404(devices, pk=device_id)

    if action not in available_device_actions(device, role):
        return False

    previous_state = device.state
    was_online = device.is_online
    if action == DeviceAction.TAKE_OFFLINE:
        device.is_online = False
    elif action == DeviceAction.BRING_ONLINE:
        device.is_online = True
        device.state = DeviceState.UNKNOWN
    elif action == DeviceAction.REPORT_FAULT:
        device.state = DeviceState.MAINTENANCE
    else:
        device.state = DeviceState.IDLE

    device.save(update_fields=["is_online", "state", "updated_at"])
    DeviceOperation.objects.create(
        device=device,
        actor=user,
        action=action,
        previous_state=previous_state,
        next_state=device.state,
        was_online=was_online,
        is_online=device.is_online,
    )
    return True
