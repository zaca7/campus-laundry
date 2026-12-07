from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST

from inventory.views import redirect_to_device_list

from .services import cancel_queue, join_queue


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
