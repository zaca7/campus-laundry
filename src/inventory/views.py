from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.roles import Role, get_role
from queues.history import decorate_usage_entry
from queues.models import QueueEntry, QueueNotification, QueueOperation, QueueState
from queues.services import (
    estimated_wait,
    estimated_wait_minutes,
    join_block_reason,
    operating_window,
    people_ahead,
)

from .forms import (
    DeviceCreateForm,
    DeviceDefaultsForm,
    DeviceFilterForm,
    ManagerAssignmentForm,
    UsageLogFilterForm,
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
    DeviceDefaultsChange,
    DeviceOperation,
    DeviceState,
    LaundryRoom,
    LaundryRoom,
    format_site_label,
)
from .services import (
    apply_device_defaults,
    assign_building_manager,
    available_device_actions,
    current_device_defaults,
    managed_device,
    managed_room,
    managed_rooms,
    operate_device,
    remove_building_manager,
    save_ledger_entry,
    update_device_defaults,
    update_queue_timing,
    update_room_hours,
)


FILTER_QUERY_NAMES = (
    "building",
    "room",
    "device_type",
    "state",
    "max_queue",
    "max_wait",
    "joinable",
)


def redirect_to_device_list(request):
    filters = {
        name: request.GET[name] for name in FILTER_QUERY_NAMES if request.GET.get(name)
    }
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
    form = DeviceFilterForm(request.GET, buildings, rooms, role=role)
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
        .annotate(
            # 展示人数含检修保位；容量与候排只按等待和已叫号判断。
            queue_size=Count(
                "queue_entries", filter=Q(queue_entries__state__in=QueueEntry.DISPLAY_STATES)
            ),
            queued_count=Count(
                "queue_entries", filter=Q(queue_entries__state__in=QueueEntry.QUEUED_STATES)
            ),
        )
        .order_by(
            "room__building__campus__code", "room__building__code", "room__code", "asset_tag"
        )
    )
    local_now = timezone.localtime()
    current_queue = None
    unread_notifications = 0
    latest_unread = None
    if role == Role.STUDENT:
        unread_notifications = QueueNotification.unread_count(request.user)
        if unread_notifications:
            latest_unread = (
                QueueNotification.for_student(request.user)
                .filter(receipt__isnull=True)
                .order_by("-operation__created_at", "-pk")
                .first()
            )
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

    max_queue = None
    max_wait = None
    joinable = False
    if role == Role.STUDENT:
        if device_type := form.cleaned_data["device_type"]:
            devices = devices.filter(device_type=device_type)
        if state := form.cleaned_data["state"]:
            devices = devices.filter(state=state)
        if form.cleaned_data["max_queue"]:
            max_queue = int(form.cleaned_data["max_queue"])
        if form.cleaned_data["max_wait"]:
            max_wait = int(form.cleaned_data["max_wait"])
        joinable = form.cleaned_data["joinable"] == "yes"

    rows = []
    for device in devices:
        row = {"device": device, "actions": available_device_actions(device, role)}
        if role == Role.STUDENT:
            if max_queue is not None and device.queue_size > max_queue:
                continue
            if max_wait is not None and estimated_wait_minutes(device, device.queue_size) > max_wait:
                continue
            join_reason = join_block_reason(device, device.queued_count, local_now)
            if joinable and join_reason is not None:
                continue
            row.update(
                estimate=estimated_wait(device, device.queue_size),
                join_block_reason=join_reason,
            )
        rows.append(row)
    return render(
        request,
        "inventory/device_list.html",
        {
            "form": form, "role": role, "rows": rows, "current_queue": current_queue,
            "unread_notifications": unread_notifications, "latest_unread": latest_unread,
        },
    )


@login_required
@require_safe
def usage_log(request):
    role = get_role(request.user)
    if role not in (Role.STUDENT, Role.BUILDING_MANAGER, Role.LOGISTICS):
        raise PermissionDenied

    assignments = []
    buildings = Building.objects.select_related("campus").order_by("campus__code", "code")
    if role == Role.BUILDING_MANAGER:
        assignments = list(
            BuildingManagerAssignment.objects.filter(user=request.user)
            .select_related("building__campus")
            .order_by("building__campus__code", "building__code")
        )
        buildings = buildings.filter(pk__in=[assignment.building_id for assignment in assignments])
    building_ids = buildings.order_by().values("pk")
    rooms = (
        LaundryRoom.objects.filter(building_id__in=building_ids)
        .select_related("building__campus")
        .order_by("building__campus__code", "building__code", "code")
    )
    form = UsageLogFilterForm(request.GET, buildings, rooms)
    if not form.is_valid():
        if form.has_error("building", "invalid_choice") or form.has_error(
            "room", "invalid_choice"
        ):
            raise PermissionDenied
        return render(
            request, "inventory/usage_log.html", {"form": form, "role": role}, status=400
        )

    entries = QueueEntry.objects.select_related(
        "student", "device__room__building__campus"
    )
    if role == Role.STUDENT:
        entries = entries.filter(student=request.user)
    elif role == Role.BUILDING_MANAGER:
        if assignments:
            scope = Q()
            for assignment in assignments:
                scope |= Q(
                    device__room__building_id=assignment.building_id,
                    created_at__gte=assignment.created_at,
                )
            entries = entries.filter(scope)
        else:
            entries = entries.none()

    if building := form.cleaned_data["building"]:
        entries = entries.filter(device__room__building=building)
    if room := form.cleaned_data["room"]:
        entries = entries.filter(device__room=room)
    if state := form.cleaned_data["state"]:
        entries = entries.filter(state=state)
    if device_type := form.cleaned_data["device_type"]:
        entries = entries.filter(device__device_type=device_type)

    operations = QueueOperation.objects.select_related(
        "actor", "previous_device__room__building", "next_device__room__building"
    ).order_by("created_at", "pk")
    entries = entries.prefetch_related(
        Prefetch("operations", queryset=operations)
    ).order_by("-created_at", "-pk")
    page = Paginator(entries, 20).get_page(request.GET.get("page"))
    visible_building_ids = (
        {assignment.building_id for assignment in assignments}
        if role == Role.BUILDING_MANAGER
        else None
    )
    own_student_id = request.user.pk if role == Role.STUDENT else None
    for entry in page:
        decorate_usage_entry(
            entry,
            role=role,
            visible_building_ids=visible_building_ids,
            own_student_id=own_student_id,
        )
    return render(
        request,
        "inventory/usage_log.html",
        {"form": form, "role": role, "page": page},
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
                device = form.save(commit=False)
                apply_device_defaults(device)
                device.save()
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
@require_http_methods(["GET", "HEAD", "POST"])
def manager_assignments(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    if request.method == "POST":
        form = ManagerAssignmentForm(request.POST)
        if form.is_valid():
            _, created = assign_building_manager(
                request.user,
                form.cleaned_data["building"].pk,
                form.cleaned_data["manager"].pk,
            )
            if created:
                messages.success(request, "已绑定楼栋管理员。")
            else:
                messages.warning(request, "该管理员已绑定此楼栋。")
            return redirect("inventory:manager_assignments")
    else:
        form = ManagerAssignmentForm()
    assignments = (
        BuildingManagerAssignment.objects.select_related("user", "building__campus")
        .order_by("building__campus__code", "building__code", "user__username")
    )
    return render(
        request,
        "inventory/manager_assignments.html",
        {
            "form": form,
            "assignments": assignments,
            "history": ManagerAssignmentChange.objects.select_related(
                "operator", "manager", "building__campus"
            ),
        },
    )


@login_required
@require_POST
def manager_assignment_remove(request, assignment_id):
    remove_building_manager(request.user, assignment_id)
    messages.success(request, "已解除楼栋授权。")
    return redirect("inventory:manager_assignments")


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
def device_queue(request, device_id):
    role = get_role(request.user)
    device = managed_device(request.user, role, device_id)
    entries = list(
        device.queue_entries.filter(state__in=QueueEntry.DISPLAY_STATES)
        .select_related("student").order_by("queued_at", "pk")
    )
    for position, entry in enumerate(entries, start=1):
        entry.position = position
        entry.estimate = estimated_wait(device, position - 1)
    return render(request, "inventory/device_queue.html", {
        "device": device, "entries": entries,
        "targets": transfer_targets(device, request.user, role),
        "can_transfer": role == Role.BUILDING_MANAGER,
    })


def transfer_targets(device, user, role):
    """楼栋管理员当前可调入的设备，与入队同一口径；提交时由服务端在锁内重新核对。"""
    if role != Role.BUILDING_MANAGER:
        return []
    targets = (
        Device.objects.filter(is_online=True).exclude(pk=device.pk)
        .select_related("room__building__campus")
        .annotate(queued_count=Count(
            "queue_entries", filter=Q(queue_entries__state__in=QueueEntry.QUEUED_STATES)
        ))
        .order_by(
            "room__building__campus__code", "room__building__code", "room__code", "asset_tag"
        )
    )
    buildings = BuildingManagerAssignment.objects.filter(user=user).values("building_id")
    targets = targets.filter(room__building_id__in=buildings)
    local_now = timezone.localtime()
    return [
        {
            "pk": target.pk,
            "label": (
                f"{target.asset_tag} · {target.name}"
                f"（{target.room.building.campus.name} · {target.room.building.name} · {target.room.name}）"
            ),
        }
        for target in targets
        if join_block_reason(target, target.queued_count, local_now) is None
    ]


@login_required
@require_safe
def device_audit(request, device_id):
    role = get_role(request.user)
    device = managed_device(request.user, role, device_id)
    queue_log = request.GET.get("log") == "queue"
    if queue_log:
        # 调队后记录归目标设备所有；调出方的设备审计仍要查到这次调队。
        operations = QueueOperation.objects.filter(
            Q(entry__device=device) | Q(previous_device=device)
        ).select_related(
            "actor", "entry__student", "previous_device__room__building", "next_device__room__building"
        )
    else:
        operations = device.operations.select_related("actor")
    page = Paginator(operations.order_by("-created_at", "-pk"), 25).get_page(
        request.GET.get("page")
    )
    if queue_log:
        # 管理员只看本楼：调队另一端的设备不在授权楼栋时，不显示其名称。
        visible = None
        if role == Role.BUILDING_MANAGER:
            visible = set(
                BuildingManagerAssignment.objects.filter(user=request.user)
                .values_list("building_id", flat=True)
            )
        for operation in page:
            if operation.previous_device_id or operation.next_device_id:
                operation.transfer_path = " → ".join(
                    f"{peer}（{peer.room.building.name} · {peer.room.name}）"
                    if visible is None or peer.room.building_id in visible
                    else "其他楼栋设备"
                    for peer in (operation.previous_device, operation.next_device)
                )
    return render(
        request, "inventory/device_audit.html",
        {"device": device, "queue_log": queue_log, "page": page},
    )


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
    role = get_role(request.user)
    if role != Role.LOGISTICS:
        raise PermissionDenied
    rooms = managed_rooms(request.user, role)
    return render(request, "inventory/room_hours_list.html", {"rooms": rooms})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def device_defaults(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    if request.method == "POST":
        defaults, form = update_device_defaults(request.user, request.POST)
        if form.is_valid():
            messages.success(request, "已保存默认参数。")
            return redirect("inventory:device_defaults")
    else:
        defaults = current_device_defaults()
        form = DeviceDefaultsForm(instance=defaults)
    changes = (
        DeviceDefaultsChange.objects.select_related("actor")
        .order_by("-changed_at", "-pk")[:5]
    )
    return render(request, "inventory/device_defaults.html", {
        "form": form, "defaults": defaults, "changes": changes,
    })


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def room_hours(request, room_id):
    role = get_role(request.user)
    if role != Role.LOGISTICS:
        raise PermissionDenied
    if request.method == "POST":
        room, form = update_room_hours(request.user, room_id, request.POST)
        if form.is_valid():
            messages.success(request, "已保存营业时段。")
            return redirect("inventory:room_hours", room_id=room.pk)
    else:
        room = managed_room(request.user, role, room_id)
        form = RoomHoursForm(room=room)
    latest_change = room.hours_changes.select_related("actor").order_by("-changed_at", "-pk").first()
    return render(request, "inventory/room_hours.html", {
        "room": room, "form": form, "latest_change": latest_change,
    })


LEDGER_KIND_LABELS = {"campus": "园区", "building": "楼栋", "room": "洗衣房"}


def _ledger_snapshot_label(snapshot):
    if not snapshot or snapshot.get("hidden"):
        return None
    return format_site_label(snapshot.get("code"), snapshot.get("name"))


def _ledger_change_text(before, after):
    parts = [
        _ledger_snapshot_label(snap)
        for snap in (before, after)
        if _ledger_snapshot_label(snap)
    ]
    return " → ".join(parts)


def _ledger_side(snapshot, visible):
    """楼管视图的单侧脱敏：无权侧以 hidden 标记，无快照侧（新建）返回 None。"""
    if snapshot is None:
        return None
    return snapshot if visible else {"hidden": True}


@login_required
@require_safe
def site_ledger(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    # 排序放进 prefetch 的子查询，跨 join order_by 会把园区行展开重复
    campuses = (
        Campus.objects.order_by("code")
        .prefetch_related(
            Prefetch("buildings", queryset=Building.objects.order_by("code")),
            Prefetch(
                "buildings__laundry_rooms",
                queryset=LaundryRoom.objects.order_by("code"),
            ),
        )
    )
    events = SiteLedgerChange.objects.select_related("operator")[:10]
    rows = [{"change": event, "text": _ledger_change_text(event.before, event.after)} for event in events]
    return render(
        request,
        "inventory/site_ledger.html",
        {"campuses": campuses, "rows": rows, "kind_labels": LEDGER_KIND_LABELS},
    )


@login_required
@require_safe
def site_ledger_history(request):
    """台账变更历史：后勤全量，楼栋管理员仅可见涉及已授权楼栋的条目。

    楼管对条目做单侧脱敏——旧楼在授权内才显示改前快照，新楼在授权内
    才显示改后快照（#53，吸收 PR #82 口径）。
    """
    role = get_role(request.user)
    changes = SiteLedgerChange.objects.select_related("operator").order_by("-created_at", "-pk")
    if role == Role.BUILDING_MANAGER:
        allowed = set(
            BuildingManagerAssignment.objects.filter(user=request.user).values_list("building_id", flat=True)
        )
        changes = changes.filter(Q(old_building_id__in=allowed) | Q(new_building_id__in=allowed))
    elif role != Role.LOGISTICS:
        raise PermissionDenied
    page = Paginator(changes, 30).get_page(request.GET.get("page"))
    rows = []
    for event in page:
        if role == Role.BUILDING_MANAGER:
            before = _ledger_side(event.before, event.old_building_id in allowed)
            after = _ledger_side(event.after, event.new_building_id in allowed)
        else:
            before, after = event.before, event.after
        rows.append({
            "change": event,
            "before": before,
            "after": after,
            "before_label": _ledger_snapshot_label(before),
            "after_label": _ledger_snapshot_label(after),
        })
    return render(
        request,
        "inventory/site_ledger_history.html",
        {"rows": rows, "page_obj": page, "kind_labels": LEDGER_KIND_LABELS},
    )


@login_required
@require_http_methods(["GET", "POST"])
def site_entry_form(request, kind, entry_id=None):
    if kind not in LEDGER_KIND_LABELS:
        raise Http404
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    title = f"{'编辑' if entry_id else '新建'}{LEDGER_KIND_LABELS[kind]}"
    if request.method == "POST":
        form = save_ledger_entry(request.user, kind=kind, entry_id=entry_id, data=request.POST)
        if form.is_valid():
            messages.success(request, f"{title}成功。")
            return redirect("inventory:site_ledger")
    else:
        from .services import LEDGER_KINDS

        model, form_class = LEDGER_KINDS[kind]
        instance = get_object_or_404(model, pk=entry_id) if entry_id else model()
        form = form_class(instance=instance)
    return render(
        request,
        "inventory/site_entry_form.html",
        {"form": form, "kind": kind, "title": title},
    )
