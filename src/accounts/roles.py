from django.contrib.auth.models import AbstractUser
from django.core.exceptions import PermissionDenied
from django.db import models


class Role(models.TextChoices):
    LOGISTICS = "logistics", "后勤"
    BUILDING_MANAGER = "building_manager", "楼栋管理员"
    STUDENT = "student", "学生"


def get_role(user: AbstractUser) -> Role:
    names = list(user.groups.filter(name__in=Role.values).values_list("name", flat=True))
    if len(names) != 1:
        raise PermissionDenied("该账号需要配置一个业务角色。")

    return Role(names[0])
