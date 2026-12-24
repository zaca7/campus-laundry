from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView as DjangoPasswordChangeView
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe, require_http_methods

from .forms import AccountCreateForm, AccountPasswordResetForm
from .login_security import active_locks, LOCK_WINDOW
from .models import AccountChange, LoginAttempt
from .services import (
    MANAGED_ROLES,
    create_managed_account,
    managed_accounts_queryset,
    reset_managed_account_password,
)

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


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def account_list(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    form = AccountCreateForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            account = create_managed_account(
                request.user,
                username=form.cleaned_data["username"],
                role=form.cleaned_data["role"],
                password=form.cleaned_data["password1"],
            )
        except DjangoValidationError as error:
            form.add_error("username", error)
        else:
            role = Role(form.cleaned_data["role"])
            suffix = "；请到楼栋授权页绑定楼栋。" if role == Role.BUILDING_MANAGER else "。"
            messages.success(request, f"账号 {account.get_username()}（{role.label}）已创建{suffix}")
            return redirect("accounts:account_list")

    managed_values = {role.value for role in MANAGED_ROLES}
    accounts = managed_accounts_queryset().prefetch_related(
        "groups", "building_manager_assignments__building__campus"
    ).order_by("username")
    rows = []
    for account in accounts:
        role_names = [group.name for group in account.groups.all() if group.name in managed_values]
        rows.append({
            "account": account,
            "role_label": "、".join(Role(name).label for name in role_names),
            "buildings": [
                assignment.building
                for assignment in account.building_manager_assignments.all()
            ],
        })
    history = AccountChange.objects.select_related("actor", "target")
    return render(
        request,
        "accounts/account_list.html",
        {"form": form, "rows": rows, "history": history},
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def reset_account_password(request, pk):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    target = get_object_or_404(managed_accounts_queryset(), pk=pk)
    form = AccountPasswordResetForm(
        target, request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and form.is_valid():
        reset_managed_account_password(
            request.user, target, form.cleaned_data["new_password1"]
        )
        messages.success(request, f"已重置 {target.get_username()} 的初始口令，其已登录会话将失效。")
        return redirect("accounts:account_list")
    return render(
        request,
        "accounts/reset_account_password.html",
        {"form": form, "target": target, "role_label": get_role(target).label},
    )
