"""Use from manage.py shell to provision the isolated ECS test database."""

from os import environ

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction

from accounts.roles import Role
from inventory.models import (
    Building, BuildingManagerAssignment, Campus, Device, DeviceState, LaundryRoom,
)


with transaction.atomic():
    users = {}
    for name, role in (
        ("logistics", Role.LOGISTICS),
        ("manager", Role.BUILDING_MANAGER),
        ("student", Role.STUDENT),
        ("student2", Role.STUDENT),
    ):
        user, created = get_user_model().objects.get_or_create(username=f"ecs_{name}")
        if created:
            user.set_password(environ[f"DEMO_{name.upper()}_PASSWORD"])
            user.save(update_fields=["password"])
            user.groups.add(Group.objects.get(name=role))
        elif list(user.groups.filter(name__in=Role.values).values_list("name", flat=True)) != [role]:
            raise ValueError(f"ecs_{name} already has a different business role")
        users[name] = user

    campus, _ = Campus.objects.get_or_create(code="ECS_TEST", defaults={"name": "测试校区"})
    for code in ("A", "B"):
        building, _ = Building.objects.get_or_create(
            campus=campus, code=code, defaults={"name": f"测试楼栋 {code}"}
        )
        room, _ = LaundryRoom.objects.get_or_create(
            building=building, code="R01",
            defaults={"name": f"{code} 楼洗衣房", "opens_at": None, "closes_at": None},
        )
        Device.objects.get_or_create(
            asset_tag=f"ECS-{code}-W01",
            defaults={
                "name": f"{code} 楼洗衣机", "room": room,
                "state": DeviceState.IDLE, "is_online": True,
            },
        )
        if code == "A":
            BuildingManagerAssignment.objects.get_or_create(user=users["manager"], building=building)
