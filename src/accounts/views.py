from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView as DjangoPasswordChangeView
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from .login_security import active_locks, LOCK_WINDOW
from .models import LoginAttempt

from queues.models import QueueNotification

from .roles import Role, get_role


class PasswordChangeView(DjangoPasswordChangeView):
    """登录用户凭旧密码修改本人密码；当前会话保留，其他会话认证哈希失效。"""

    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:home")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "密码已修改，其他已登录会话已失效。")
        return response


@login_required
@require_safe
def home(request: HttpRequest) -> HttpResponse:
    return redirect(f"accounts:{get_role(request.user).value}")


@login_required
@require_safe
def dashboard(request: HttpRequest, role: Role) -> HttpResponse:
    if get_role(request.user) != role:
        raise PermissionDenied

    context = {"role": role}
    if role == Role.STUDENT:
        context["unread_notifications"] = QueueNotification.unread_count(request.user)
    return render(request, "accounts/dashboard.html", context)


@login_required
@require_safe
def login_locks(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    events = LoginAttempt.objects.filter(
        triggers_lock=True, created_at__gte=timezone.now() - timedelta(days=1)
    ).select_related("unlocked_by").order_by("-created_at", "-pk")
    locks = list(active_locks().order_by("-created_at", "-pk"))
    for event in locks:
        event.deadline = event.created_at + LOCK_WINDOW
    return render(request, "accounts/locks.html", {"locks": locks, "events": events})


@login_required
@require_POST
def unlock(request, pk):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    # 只解除页面所示的这一次锁定，重复提交不能覆盖审计人或解除下一轮锁定。
    active_locks().filter(pk=pk).update(unlocked_by=request.user, unlocked_at=timezone.now())
    return redirect("accounts:login_locks")
