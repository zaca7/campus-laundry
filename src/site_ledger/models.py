from django.conf import settings
from django.db import models


class SiteChange(models.Model):
    class Kind(models.TextChoices):
        CAMPUS = "campus", "园区"
        BUILDING = "building", "楼栋"
        ROOM = "room", "洗衣房"

    class Action(models.TextChoices):
        CREATE = "create", "新增"
        EDIT = "edit", "编辑"

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=8, choices=Kind)
    action = models.CharField(max_length=6, choices=Action)
    object_id = models.UUIDField(db_index=True)
    before = models.JSONField(null=True)
    after = models.JSONField()
    # 分别按旧楼和新楼过滤，避免对 JSON 做跨数据库权限查询。
    old_building_id = models.UUIDField(null=True, db_index=True)
    new_building_id = models.UUIDField(null=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
