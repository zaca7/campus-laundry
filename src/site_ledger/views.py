from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from accounts.roles import Role, get_role
from inventory.models import Building, BuildingManagerAssignment, Campus, LaundryRoom

from .forms import BuildingForm, CampusForm, RoomForm
from .models import SiteChange


FORMS = {
    SiteChange.Kind.CAMPUS: CampusForm,
    SiteChange.Kind.BUILDING: BuildingForm,
    SiteChange.Kind.ROOM: RoomForm,
}


@login_required
@require_safe
def sites(request):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    sections = [
        ("campus", "园区", Campus.objects.order_by("code")),
        ("building", "楼栋", Building.objects.select_related("campus").order_by("campus__code", "code")),
        ("room", "洗衣房", LaundryRoom.objects.select_related("building__campus").order_by(
            "building__campus__code", "building__code", "code"
        )),
    ]
    return render(request, "site_ledger/sites.html", {"sections": sections})


def snapshot(site):
    parent = getattr(site, "campus_id", None) or getattr(site, "building_id", None)
    return {"code": site.code, "name": site.name, "parent": str(parent) if parent else None}


def building_scope(site):
    if isinstance(site, Building):
        return site.pk
    return getattr(site, "building_id", None)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def site_form(request, kind, pk=None):
    if get_role(request.user) != Role.LOGISTICS:
        raise PermissionDenied
    if kind not in FORMS:
        raise Http404
    form_class = FORMS[kind]
    writing = request.method == "POST"
    rows = form_class.Meta.model.objects.all()
    if writing:
        rows = rows.select_for_update()
    site = get_object_or_404(rows, pk=pk) if pk else None
    # ModelForm 校验会改写 instance，先保存原值。
    before = snapshot(site) if site else None
    old_scope = building_scope(site)
    form = form_class(request.POST if writing else None, instance=site)
    if writing and form.is_valid():
        if before == snapshot(form.instance):
            return redirect("inventory:sites")
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error(None, "代码重复或所属场地已变化，请核对后重试。")
        else:
            SiteChange.objects.create(
                actor=request.user, kind=kind, object_id=saved.pk,
                action=SiteChange.Action.EDIT if pk else SiteChange.Action.CREATE,
                before=before, after=snapshot(saved),
                old_building_id=old_scope, new_building_id=building_scope(saved),
            )
            messages.success(request, "场地台账已保存。")
            return redirect("inventory:sites")
    return render(request, "site_ledger/form.html", {
        "form": form, "label": SiteChange.Kind(kind).label, "editing": bool(pk),
    })


@login_required
@require_safe
def history(request):
    role = get_role(request.user)
    changes = SiteChange.objects.select_related("actor")
    allowed = None
    if role == Role.BUILDING_MANAGER:
        allowed = set(
            BuildingManagerAssignment.objects.filter(user=request.user)
            .values_list("building_id", flat=True)
        )
        changes = changes.filter(Q(old_building_id__in=allowed) | Q(new_building_id__in=allowed))
    elif role != Role.LOGISTICS:
        raise PermissionDenied
    page = Paginator(changes, 30).get_page(request.GET.get("page"))
    records = []
    for event in page:
        records.append({
            "time": event.created_at, "actor": event.actor.get_username(),
            "kind": event.get_kind_display(), "action": event.get_action_display(),
            "object_id": event.object_id,
            "before": event.before if allowed is None or event.old_building_id in allowed else None,
            "after": event.after if allowed is None or event.new_building_id in allowed else None,
        })
    return render(request, "site_ledger/history.html", {
        "records": records, "previous": page.previous_page_number() if page.has_previous() else None,
        "next": page.next_page_number() if page.has_next() else None,
    })
