from datetime import time
from uuid import uuid4

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from accounts.roles import Role


def format_site_label(code, name):
    code = (code or "").strip()
    name = (name or "").strip()
    if not code:
        return name
    if not name:
        return code
    if name.startswith(code):
        return name
    return f"{code} {name}"


class Campus(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def display_label(self):
        return format_site_label(self.code, self.name)

    @property
    def location_label(self):
        return self.display_label

    def __str__(self):
        return self.name


class Building(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="buildings")
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["campus", "code"], name="uq_building_code_in_campus"
            ),
        ]

    @property
    def display_label(self):
        return format_site_label(self.code, self.name)

    @property
    def location_label(self):
        return f"{self.campus.display_label} · {self.display_label}"

    def __str__(self):
        return self.name


class LaundryRoom(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    building = models.ForeignKey(
        Building, on_delete=models.PROTECT, related_name="laundry_rooms"
    )
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=100)
    opens_at = models.TimeField(default=time(6), null=True, blank=True)
    closes_at = models.TimeField(default=time(23), null=True, blank=True)
    hours_changed_at = models.DateTimeField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["building", "code"], name="uq_room_code_in_building"
            ),
            # 起止时刻同时为空表示全天，拒绝只设置了一端的配置。
            models.CheckConstraint(
                condition=Q(opens_at__isnull=True, closes_at__isnull=True)
                | (
                    Q(opens_at__isnull=False, closes_at__isnull=False)
                    & ~Q(opens_at=F("closes_at"))
                ),
                name="ck_room_operating_hours",
            ),
        ]

    @property
    def display_label(self):
        return format_site_label(self.code, self.name)

    @property
    def location_label(self):
        return f"{self.building.location_label} · {self.display_label}"

    def __str__(self):
        return self.name


class RoomHoursChange(models.Model):
    room = models.ForeignKey(LaundryRoom, on_delete=models.PROTECT, related_name="hours_changes")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    previous_opens_at = models.TimeField(null=True)
    previous_closes_at = models.TimeField(null=True)
    opens_at = models.TimeField(null=True)
    closes_at = models.TimeField(null=True)
    changed_at = models.DateTimeField()


class DeviceType(models.TextChoices):
    WASHER = "WASHER", "洗衣机"
    DRYER = "DRYER", "烘干机"


class DeviceState(models.TextChoices):
    IDLE = "IDLE", "空闲"
    IN_USE = "IN_USE", "使用中"
    # 旧版洗完待取值，仅保留用于历史审计显示；当前流程使用到期后直接回到空闲。
    AWAITING_PICKUP = "AWAITING_PICKUP", "洗完待取"
    MAINTENANCE = "MAINTENANCE", "检修中"
    UNKNOWN = "UNKNOWN", "状态不明"


class DeviceAction(models.TextChoices):
    REGISTER = "register", "新增设备"
    TAKE_OFFLINE = "take-offline", "临时下线"
    BRING_ONLINE = "bring-online", "重新上线"
    REPORT_FAULT = "report-fault", "报修"
    RESTORE = "restore", "核实并恢复"
    VERIFY = "verify", "现场核实可用"
    CONFIRM_USE = "confirm-use", "确认使用"
    FINISH_USE = "finish-use", "使用到期"
    # 旧版人工确认腾空动作，仅保留用于历史审计显示；不再提供入口。
    CONFIRM_EMPTY = "confirm-empty", "确认腾空"
    QUEUE_TIMING = "queue-timing", "修改排队时限"


class Device(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    room = models.ForeignKey(LaundryRoom, on_delete=models.PROTECT, related_name="devices")
    asset_tag = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=100)
    device_type = models.CharField(
        max_length=16, choices=DeviceType, default=DeviceType.WASHER
    )
    state = models.CharField(
        max_length=16, choices=DeviceState, default=DeviceState.UNKNOWN
    )
    is_online = models.BooleanField(default=False)
    confirm_seconds = models.PositiveIntegerField(
        default=600, validators=[MinValueValidator(300), MaxValueValidator(1200)]
    )
    expected_usage_seconds = models.PositiveIntegerField(
        default=1800, validators=[MinValueValidator(1), MaxValueValidator(7200)]
    )
    maintenance_seconds = models.PositiveIntegerField(
        default=21600, validators=[MinValueValidator(7200), MaxValueValidator(43200)]
    )
    queue_limit = models.PositiveSmallIntegerField(
        default=15, validators=[MinValueValidator(5), MaxValueValidator(30)]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(device_type__in=DeviceType.values), name="ck_device_type"
            ),
            models.CheckConstraint(
                condition=Q(state__in=DeviceState.values), name="ck_device_state"
            ),
            models.CheckConstraint(
                condition=Q(
                    confirm_seconds__range=(300, 1200),
                    expected_usage_seconds__range=(1, 7200),
                    maintenance_seconds__range=(7200, 43200),
                    queue_limit__range=(5, 30),
                ),
                name="ck_device_setting_ranges",
            ),
        ]

    def __str__(self):
        return f"{self.asset_tag} · {self.name}"

    def change_status(self, action, actor, *, state, is_online=None):
        """更新已加锁的设备并在同一事务中留痕。"""
        previous_state = self.state
        was_online = self.is_online
        self.state = state
        if is_online is not None:
            self.is_online = is_online
        self.save(update_fields=["state", "is_online", "updated_at"])
        DeviceOperation.objects.create(
            device=self,
            actor=actor,
            action=action,
            previous_state=previous_state,
            next_state=self.state,
            was_online=was_online,
            is_online=self.is_online,
        )


class BuildingManagerAssignment(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="building_manager_assignments",
        limit_choices_to={"groups__name": Role.BUILDING_MANAGER.value},
    )
    building = models.ForeignKey(
        Building, on_delete=models.PROTECT, related_name="manager_assignments"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "building"], name="uq_manager_building"
            ),
        ]


class DeviceOperation(models.Model):
    device = models.ForeignKey(Device, on_delete=models.PROTECT, related_name="operations")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    action = models.CharField(max_length=16, choices=DeviceAction)
    previous_state = models.CharField(max_length=16, choices=DeviceState, blank=True)
    next_state = models.CharField(max_length=16, choices=DeviceState)
    was_online = models.BooleanField()
    is_online = models.BooleanField()
    previous_timing = models.JSONField(null=True)
    next_timing = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class DeviceDefaults(models.Model):
    """全局默认排队参数（单例），仅用于之后新登记的设备。"""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    confirm_seconds = models.PositiveIntegerField(
        default=600, validators=[MinValueValidator(300), MaxValueValidator(1200)]
    )
    expected_usage_seconds = models.PositiveIntegerField(
        default=1800, validators=[MinValueValidator(1), MaxValueValidator(7200)]
    )
    maintenance_seconds = models.PositiveIntegerField(
        default=21600, validators=[MinValueValidator(7200), MaxValueValidator(43200)]
    )
    queue_limit = models.PositiveSmallIntegerField(
        default=15, validators=[MinValueValidator(5), MaxValueValidator(30)]
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="ck_device_defaults_singleton"),
            models.CheckConstraint(
                condition=Q(
                    confirm_seconds__range=(300, 1200),
                    expected_usage_seconds__range=(1, 7200),
                    maintenance_seconds__range=(7200, 43200),
                    queue_limit__range=(5, 30),
                ),
                name="ck_device_defaults_ranges",
            ),
        ]


class DeviceDefaultsChange(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    previous_confirm_seconds = models.PositiveIntegerField()
    confirm_seconds = models.PositiveIntegerField()
    previous_expected_usage_seconds = models.PositiveIntegerField()
    expected_usage_seconds = models.PositiveIntegerField()
    previous_maintenance_seconds = models.PositiveIntegerField()
    maintenance_seconds = models.PositiveIntegerField()
    previous_queue_limit = models.PositiveSmallIntegerField()
    queue_limit = models.PositiveSmallIntegerField()
    changed_at = models.DateTimeField()


class ManagerAssignmentChange(models.Model):
    class Action(models.TextChoices):
        GRANT = "grant", "授予"
        REVOKE = "revoke", "解除"

    operator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    manager = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    building = models.ForeignKey(Building, on_delete=models.PROTECT)
    action = models.CharField(max_length=6, choices=Action.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class SiteLedgerChange(models.Model):
    """场地台账（园区/楼栋/洗衣房）建改留痕：SEC-REQ-11 / FR-02。

    只追加不删除；目标行本身保存当前值，这里记录谁在何时以何种动作
    建立或修改了哪一条，before/after 快照可完整还原历史（口径吸收
    PR #82 的设计：JSON 快照 + 按楼栋过滤，架构维持 inventory 内单表）。
    """

    class Target(models.TextChoices):
        CAMPUS = "campus", "园区"
        BUILDING = "building", "楼栋"
        ROOM = "room", "洗衣房"

    class Action(models.TextChoices):
        CREATE = "create", "新建"
        UPDATE = "update", "修改"

    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    target = models.CharField(max_length=8, choices=Target.choices)
    action = models.CharField(max_length=6, choices=Action.choices)
    object_id = models.UUIDField(db_index=True)
    before = models.JSONField(null=True)
    after = models.JSONField()
    # 分别按旧楼和新楼过滤，避免对 JSON 快照做跨库权限查询；
    # 园区类变更两侧均为 NULL，仅后勤可见。
    old_building_id = models.UUIDField(null=True, db_index=True)
    new_building_id = models.UUIDField(null=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        after = self.after or {}
        return f"{self.get_target_display()}{self.get_action_display()} · {after.get('code', '')}"
