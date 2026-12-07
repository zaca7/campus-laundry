from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from accounts.roles import Role, get_role

from .forms import DeviceFilterForm
from .models import Building, Device, DeviceAction, LaundryRoom
from .services import available_device_actions, operate_device


@login_required
@require_safe
def device_list(request):
    role = get_role(request.user)
    buildings = Building.objects.select_related("campus").order_by("campus__code", "code")
    if role == Role.BUILDING_MANAGER:
        buildings = buildings.filter(manager_assignments__user=request.user)

    building_ids = buildings.order_by().values("pk")
    rooms = (
        LaundryRoom.objects.filter(building_id__in=building_ids)
        .select_related("building__campus")
        .order_by("building__campus__code", "building__code", "code")
    )
    form = DeviceFilterForm(request.GET, buildings, rooms)
    if not form.is_valid():
        if form.has_error("building", "invalid_choice") or form.has_error(
            "room", "invalid_choice"
        ):
            raise PermissionDenied
        return render(
            request, "inventory/device_list.html", {"form": form, "role": role}, status=400
        )

    devices = (
        Device.objects.filter(room__building_id__in=building_ids)
        .select_related("room__building__campus")
        .order_by(
            "room__building__campus__code", "room__building__code", "room__code", "asset_tag"
        )
    )
    if role == Role.STUDENT:
        devices = devices.filter(is_online=True)
    if building := form.cleaned_data["building"]:
        devices = devices.filter(room__building=building)
    if room := form.cleaned_data["room"]:
        devices = devices.filter(room=room)

    rows = [(device, available_device_actions(device, role)) for device in devices]
    return render(
        request, "inventory/device_list.html", {"form": form, "role": role, "rows": rows}
    )


@login_required
@require_POST
def device_operation(request, device_id, operation):
    try:
        action = DeviceAction(operation)
    except ValueError as exc:
        raise Http404 from exc

    if operate_device(request.user, device_id, action):
        messages.success(request, f"{action.label}成功。")
    else:
        messages.warning(request, "设备当前状态不支持此操作，请查看列表中的可用操作。")
    filters = {name: request.GET[name] for name in ("building", "room") if request.GET.get(name)}
    return HttpResponseRedirect(reverse("inventory:device_list", query=filters))
