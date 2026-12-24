from os import environ

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import CommandError
from django.db import transaction

from accounts.roles import Role

from .models import Building, BuildingManagerAssignment, Campus, Device, DeviceState, LaundryRoom


@transaction.atomic
def seed_demo_layout(prefix, account_names=None):
    names = {
        "logistics": f"{prefix}_logistics",
        "manager": f"{prefix}_manager",
        "student": f"{prefix}_student",
        "student2": f"{prefix}_student2",
    }
    if account_names:
        names.update(account_names)
    users = {}
    for name, role in (
        ("logistics", Role.LOGISTICS),
        ("manager", Role.BUILDING_MANAGER),
        ("student", Role.STUDENT),
        ("student2", Role.STUDENT),
    ):
        username = names[name]
        user, created = get_user_model().objects.get_or_create(username=username)
        if created:
            variable = f"DEMO_{name.upper()}_PASSWORD"
            password = environ.get(variable)
            if not password:
                raise CommandError(f"请设置 {variable}，用于创建 {username}。")
            user.set_password(password)
            user.save(update_fields=["password"])
            user.groups.add(Group.objects.get(name=role))
        elif list(user.groups.filter(name__in=Role.values).values_list("name", flat=True)) != [role]:
            raise CommandError(f"{username} 已存在且业务角色不匹配。")
        users[name] = user

    campus, _ = Campus.objects.get_or_create(
        code=f"{prefix.upper()}_TEST", defaults={"name": "测试校区"}
    )
    devices = {}
    for code in ("A", "B"):
        building, _ = Building.objects.get_or_create(
            campus=campus, code=code, defaults={"name": f"测试楼栋 {code}"}
        )
        room, _ = LaundryRoom.objects.get_or_create(
            building=building, code="R01",
            defaults={"name": f"{code} 楼洗衣房", "opens_at": None, "closes_at": None},
        )
        asset_tag = f"{prefix.upper()}-{code}-W01"
        device, _ = Device.objects.get_or_create(
            asset_tag=asset_tag,
            defaults={
                "name": f"{code} 楼洗衣机", "room": room,
                "state": DeviceState.IDLE, "is_online": True,
            },
        )
        if device.room_id != room.pk:
            raise CommandError(f"设备编号 {asset_tag} 已用于其他洗衣房。")
        devices[code] = device
        if code == "A":
            BuildingManagerAssignment.objects.get_or_create(
                user=users["manager"], building=building
            )

    return users, devices
