from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.roles import Role, get_role
from queues.models import QueueEntry, QueueNotification, QueueOperation, QueueState
from queues.services import estimated_wait, join_block_reason, operating_window, people_ahead

from .forms import DeviceCreateForm, DeviceFilterForm, QueueTimingForm, RoomHoursForm
from .models import Building, Device, DeviceAction, DeviceOperation, DeviceState, LaundryRoom
from .services import (
    available_device_actions,
    managed_device,
    managed_room,
    managed_rooms,
    move_waiting_to_tail,
    operate_device,
    update_queue_timing,
    update_room_hours,
)


def redirect_to_device_list(request):
    filters = {name: request.GET[name] for name in ("building", "room") if request.GET.get(name)}
    return HttpResponseRedirect(reverse("inventory:device_list", query=filters))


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
        .annotate(queue_size=Count(
            "queue_entries", filter=Q(queue_entries__state__in=QueueEntry.QUEUED_STATES)
        ))
        .order_by(
            "room__building__campus__code", "room__building__code", "room__code", "asset_tag"
        )
    )
    local_now = timezone.localtime()
    current_queue = None
    unread_notifications = 0
    if role == Role.STUDENT:
        unread_notifications = QueueNotification.unread_count(request.user)
        devices = devices.filter(is_online=True)
        entry = QueueEntry.objects.select_related("device__room__building__campus").filter(
            active_student_id=request.user.pk
        ).first()
        if entry:
            ahead = people_ahead(entry)
            current_queue = {"entry": entry}
            if entry.state == QueueState.CALLED and entry.confirm_by is not None:
                current_queue["confirm_expired"] = local_now >= entry.confirm_by
                current_queue["can_confirm"] = (
                    not current_queue["confirm_expired"]
                    and entry.call_id is not None
                    and entry.device.is_online
                    and entry.device.state == DeviceState.IDLE
                    and operating_window(entry.device.room, local_now)[0]
                )
            if ahead is not None:
                current_queue.update(
                    position=ahead + 1, ahead=ahead, estimate=estimated_wait(entry.device, ahead)
                )
    if building := form.cleaned_data["building"]:
        devices = devices.filter(room__building=building)
    if room := form.cleaned_data["room"]:
        devices = devices.filter(room=room)

    rows = []
    for device in devices:
        row = {"device": device, "actions": available_device_actions(device, role)}
        if role == Role.STUDENT:
            row.update(
                estimate=estimated_wait(device, device.queue_size),
                join_block_reason=join_block_reason(device, device.queue_size, local_now),
            )
        rows.append(row)
    return render(
        request,
        "inventory/device_list.html",
        {
            "form": form, "role": role, "rows": rows, "current_queue": current_queue,
            "unread_notifications": unread_notifications,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def device_create(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied

    form = DeviceCreateForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                device = form.save()
                DeviceOperation.objects.create(
                    device=device,
                    actor=request.user,
                    action=DeviceAction.REGISTER,
                    previous_state="",
                    next_state=device.state,
                    was_online=False,
                    is_online=device.is_online,
                )
        except IntegrityError:
            if not Device.objects.filter(asset_tag=form.cleaned_data["asset_tag"]).exists():
                raise
            form.add_error("asset_tag", "设备编号已存在。")
        else:
            messages.success(request, "设备已登记。")
            return HttpResponseRedirect(
                reverse("inventory:device_list", query={"room": device.room_id})
            )
    return render(request, "inventory/device_create.html", {"form": form})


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
    return redirect_to_device_list(request)


@login_required
@require_safe
def device_audit(request, device_id):
    device = managed_device(request.user, get_role(request.user), device_id)
    queue_log = request.GET.get("log") == "queue"
    if queue_log:
        operations = QueueOperation.objects.filter(entry__device=device).select_related(
            "actor", "entry__student"
        )
    else:
        operations = device.operations.select_related("actor")
    page = Paginator(operations.order_by("-created_at", "-pk"), 25).get_page(
        request.GET.get("page")
    )
    return render(
        request, "inventory/device_audit.html",
        {"device": device, "queue_log": queue_log, "page": page},
    )


@login_required
@require_safe
def device_queue(request, device_id):
    device = managed_device(request.user, get_role(request.user), device_id)
    entries = list(
        device.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES)
        .select_related("student").order_by("state", "queued_at", "pk")
    )
    waiting = [entry for entry in entries if entry.state == QueueState.WAITING]
    return render(request, "inventory/device_queue.html", {
        "device": device, "entries": entries, "movable": {entry.pk for entry in waiting[:-1]},
    })


@login_required
@require_POST
def device_queue_move(request, device_id, entry_id):
    if move_waiting_to_tail(request.user, device_id, entry_id):
        messages.success(request, "已移至队尾。")
    else:
        messages.warning(request, "当前记录无法移至队尾，请查看最新队列。")
    return redirect("inventory:device_queue", device_id=device_id)


@login_required
@require_http_methods(["GET", "POST"])
def queue_timing(request, device_id):
    if request.method == "POST":
        form = update_queue_timing(request.user, device_id, request.POST)
        if form.is_valid():
            messages.success(request, "已保存排队时限。")
            return redirect_to_device_list(request)
    else:
        role = get_role(request.user)
        if role != Role.BUILDING_MANAGER:
            raise PermissionDenied
        form = QueueTimingForm(instance=managed_device(request.user, role, device_id))
    return render(request, "inventory/queue_timing.html", {"form": form, "device": form.instance})


@login_required
@require_safe
def room_hours_list(request):
    rooms = managed_rooms(request.user, get_role(request.user))
    return render(request, "inventory/room_hours_list.html", {"rooms": rooms})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def room_hours(request, room_id):
    if request.method == "POST":
        room, form = update_room_hours(request.user, room_id, request.POST)
        if form.is_valid():
            messages.success(request, "已保存营业时段。")
            return redirect("inventory:room_hours", room_id=room.pk)
    else:
        room = managed_room(request.user, get_role(request.user), room_id)
        form = RoomHoursForm(room=room)
    latest_change = room.hours_changes.select_related("actor").order_by("-changed_at", "-pk").first()
    return render(request, "inventory/room_hours.html", {
        "room": room, "form": form, "latest_change": latest_change,
    })
