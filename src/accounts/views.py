from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_safe

from .roles import Role, get_role


@login_required
@require_safe
def home(request: HttpRequest) -> HttpResponse:
    return redirect(f"accounts:{get_role(request.user).value}")


@login_required
@require_safe
def dashboard(request: HttpRequest, role: Role) -> HttpResponse:
    if get_role(request.user) != role:
        raise PermissionDenied

    return render(request, "accounts/dashboard.html", {"role": role})
