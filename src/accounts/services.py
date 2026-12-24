from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from .models import AccountChange
from .roles import Role, get_role

MANAGED_ROLES = (Role.BUILDING_MANAGER, Role.STUDENT)


def managed_accounts_queryset():
    """可被后勤管理的账号：只有楼栋管理员或学生业务角色，不含后勤与 staff。"""
    return (
        get_user_model()
        .objects.filter(
            groups__name__in=[role.value for role in MANAGED_ROLES],
            is_staff=False,
            is_superuser=False,
        )
        .exclude(groups__name=Role.LOGISTICS.value)
        .distinct()
    )


def create_managed_account(actor, *, username, role, password):
    if get_role(actor) != Role.LOGISTICS:
        raise PermissionDenied
    try:
        role = Role(role)
    except ValueError as error:
        raise ValidationError("只能创建楼栋管理员或学生账号。") from error
    if role not in MANAGED_ROLES:
        raise ValidationError("只能创建楼栋管理员或学生账号。")

    user_model = get_user_model()
    if user_model.objects.filter(username__iexact=username).exists():
        raise ValidationError("该用户名已被使用。")
    try:
        with transaction.atomic():
            user = user_model.objects.create_user(username=username, password=password)
            user.groups.add(Group.objects.get(name=role.value))
            AccountChange.objects.create(
                actor=actor,
                target=user,
                action=AccountChange.Action.CREATE,
                role=role.value,
            )
    except IntegrityError as error:
        raise ValidationError("该用户名已被使用。") from error
    return user


def reset_managed_account_password(actor, target, password):
    if get_role(actor) != Role.LOGISTICS:
        raise PermissionDenied
    with transaction.atomic():
        target = get_user_model().objects.select_for_update().get(pk=target.pk)
        target_role = get_role(target)
        if target_role not in MANAGED_ROLES:
            raise PermissionDenied
        target.set_password(password)
        target.save(update_fields=["password"])
        AccountChange.objects.create(
            actor=actor,
            target=target,
            action=AccountChange.Action.RESET_PASSWORD,
            role=target_role.value,
        )
    return target
