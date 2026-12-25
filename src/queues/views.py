from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from accounts.roles import Role, get_role
from inventory.views import redirect_to_device_list

from .forms import TransferForm
from .models import QueueNotification, QueueNotificationReceipt
from .services import cancel_queue, confirm_queue, join_queue, transfer_queue


@login_required
@require_POST
def join(request, device_id):
    reason = join_queue(request.user, device_id)
    if reason:
        messages.warning(request, reason)
    else:
        messages.success(request, "已加入排队。")
    return redirect_to_device_list(request)


@login_required
@require_POST
def cancel(request, entry_id):
    if cancel_queue(request.user, entry_id):
        messages.success(request, "已取消排队。")
    else:
        messages.warning(request, "这条记录已结束或已离开候排状态。")
    return redirect_to_device_list(request)


@login_required
@require_POST
def confirm(request, entry_id):
    if confirm_queue(request.user, entry_id, request.POST.get("call_id")):
        messages.success(request, "已确认使用。")
    else:
        messages.warning(request, "本次叫号已失效或设备当前不可用，请查看排队状态。")
    return redirect_to_device_list(request)


@login_required
@require_POST
def transfer(request, entry_id):
    if get_role(request.user) != Role.BUILDING_MANAGER:
        raise PermissionDenied
    form = TransferForm(request.POST)
    if form.is_valid():
        reason = transfer_queue(request.user, entry_id, form.cleaned_data["target_device"])
    else:
        reason = "请选择要调入的设备。"
    if reason:
        messages.warning(request, reason)
    else:
        messages.success(request, "已调队，该记录排入目标设备的队尾，学生已收到通知。")
    return redirect_to_device_list(request)


@login_required
@require_safe
def notifications(request):
    if get_role(request.user) != Role.STUDENT:
        raise PermissionDenied
    notices = (
        QueueNotification.for_student(request.user)
        .select_related("operation", "receipt")
        .order_by("-operation__created_at", "-pk")
    )
    page = Paginator(notices, 20).get_page(request.GET.get("page"))
    return render(request, "queues/notifications.html", {
        "page": page,
        "unread_notifications": QueueNotification.unread_count(request.user),
    })


@login_required
@require_POST
def read_notification(request, notice_id):
    if get_role(request.user) != Role.STUDENT:
        raise PermissionDenied
    notice = get_object_or_404(QueueNotification.for_student(request.user).only("pk"), pk=notice_id)
    QueueNotificationReceipt.objects.get_or_create(notification=notice)
    page = request.POST.get("page")
    return redirect(reverse("queues:notifications", query={"page": page} if page else None))
