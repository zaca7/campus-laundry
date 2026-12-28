from django import forms
from django.contrib.auth import get_user_model

from accounts.roles import Role
from queues.models import QueueState

from .models import (
    Building,
    Campus,
    Device,
    DeviceDefaults,
    DeviceState,
    DeviceType,
    LaundryRoom,
)


class BuildingChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, building):
        return building.location_label


class RoomSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            option["attrs"]["data-building"] = str(value.instance.building_id)
        return option


class RoomChoiceField(forms.ModelChoiceField):
    widget = RoomSelect

    def label_from_instance(self, room):
        return room.location_label


class DeviceFilterForm(forms.Form):
    building = BuildingChoiceField(
        queryset=None, label="楼栋", empty_label="全部楼栋", required=False
    )
    room = RoomChoiceField(
        queryset=None, label="洗衣房", empty_label="全部洗衣房", required=False
    )
    device_type = forms.ChoiceField(
        required=False,
        choices=[("", "全部类型"), *DeviceType.choices],
        label="设备类型",
    )
    state = forms.ChoiceField(
        required=False,
        choices=[
            ("", "全部状态"),
            (DeviceState.IDLE, DeviceState.IDLE.label),
            (DeviceState.IN_USE, DeviceState.IN_USE.label),
            (DeviceState.MAINTENANCE, DeviceState.MAINTENANCE.label),
            (DeviceState.UNKNOWN, DeviceState.UNKNOWN.label),
        ],
        label="设备状态",
    )
    max_queue = forms.ChoiceField(
        required=False,
        choices=[
            ("", "不限"),
            ("0", "0 人（无需排队）"),
            ("3", "3 人以内"),
            ("5", "5 人以内"),
            ("10", "10 人以内"),
        ],
        label="排队人数",
    )
    max_wait = forms.ChoiceField(
        required=False,
        choices=[
            ("", "不限"),
            ("0", "无需等待"),
            ("15", "15 分钟以内"),
            ("30", "30 分钟以内"),
            ("60", "1 小时以内"),
            ("120", "2 小时以内"),
        ],
        label="预计等待",
    )
    joinable = forms.ChoiceField(
        required=False,
        choices=[("", "不限"), ("yes", "仅看当前可排队")],
        label="排队状态",
    )

    def __init__(self, data, buildings, rooms, *, role):
        super().__init__(data)
        self.fields["building"].queryset = buildings
        self.fields["room"].queryset = rooms
        if role != Role.STUDENT:
            for field_name in ("device_type", "state", "max_queue", "max_wait", "joinable"):
                self.fields.pop(field_name)

    def has_active_filters(self):
        return any(self[name].value() for name in self.fields)

    def clean(self):
        cleaned_data = super().clean()
        building = cleaned_data.get("building")
        room = cleaned_data.get("room")
        if building and room and room.building_id != building.pk:
            self.add_error("room", "请选择该楼栋内的洗衣房，或选择全部洗衣房。")
        return cleaned_data


class UsageLogFilterForm(forms.Form):
    building = BuildingChoiceField(
        queryset=None, label="楼栋", empty_label="全部楼栋", required=False
    )
    room = RoomChoiceField(
        queryset=None, label="洗衣房", empty_label="全部洗衣房", required=False
    )
    state = forms.ChoiceField(
        required=False,
        choices=[("", "全部状态"), *QueueState.choices],
        label="记录状态",
    )
    device_type = forms.ChoiceField(
        required=False,
        choices=[("", "全部类型"), *DeviceType.choices],
        label="设备类型",
    )

    def __init__(self, data, buildings, rooms):
        super().__init__(data)
        self.fields["building"].queryset = buildings
        self.fields["room"].queryset = rooms

    def has_active_filters(self):
        return any(self[name].value() for name in self.fields)

    def clean(self):
        cleaned_data = super().clean()
        building = cleaned_data.get("building")
        room = cleaned_data.get("room")
        if building and room and room.building_id != building.pk:
            self.add_error("room", "请选择该楼栋内的洗衣房，或选择全部洗衣房。")
        return cleaned_data


class DeviceCreateForm(forms.ModelForm):
    room = RoomChoiceField(
        queryset=LaundryRoom.objects.select_related("building__campus").order_by(
            "building__campus__code", "building__code", "code"
        ),
        label="所属洗衣房",
        empty_label="选择洗衣房",
        widget=forms.Select,
    )

    class Meta:
        model = Device
        fields = ("room", "asset_tag", "name", "device_type")
        labels = {"asset_tag": "设备编号", "name": "设备名称", "device_type": "设备类型"}


class ManagerAssignmentForm(forms.Form):
    building = BuildingChoiceField(
        queryset=Building.objects.select_related("campus").order_by("campus__code", "code"),
        label="楼栋",
        empty_label="选择楼栋",
    )
    manager = forms.ModelChoiceField(
        queryset=get_user_model().objects.filter(
            groups__name=Role.BUILDING_MANAGER.value
        ).order_by("username"),
        label="楼栋管理员",
        empty_label="选择楼栋管理员",
    )


class QueueTimingForm(forms.ModelForm):
    class Meta:
        model = Device
        fields = (
            "confirm_seconds",
            "expected_usage_seconds",
            "maintenance_seconds",
            "queue_limit",
        )
        labels = {
            "confirm_seconds": "确认窗口（秒）",
            "expected_usage_seconds": "预计占用（秒）",
            "maintenance_seconds": "检修保位（秒）",
            "queue_limit": "队列上限（人）",
        }


class DeviceDefaultsForm(forms.ModelForm):
    class Meta:
        model = DeviceDefaults
        fields = (
            "confirm_seconds",
            "expected_usage_seconds",
            "maintenance_seconds",
            "queue_limit",
        )
        labels = {
            "confirm_seconds": "默认确认窗口（秒）",
            "expected_usage_seconds": "默认预计占用（秒）",
            "maintenance_seconds": "默认检修保位（秒）",
            "queue_limit": "默认队列上限（人）",
        }


class RoomHoursForm(forms.Form):
    all_day = forms.BooleanField(label="全天开放", required=False)
    opens_at = forms.TimeField(
        label="开放时间", required=False,
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
    )
    closes_at = forms.TimeField(
        label="关门时间", required=False,
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
    )

    def __init__(self, data=None, *, room):
        super().__init__(data, initial={
            "all_day": room.opens_at is None,
            "opens_at": room.opens_at,
            "closes_at": room.closes_at,
        })

    def clean(self):
        data = super().clean()
        if data.get("all_day"):
            data.update(opens_at=None, closes_at=None)
        elif "opens_at" in data and "closes_at" in data:
            opens_at, closes_at = data["opens_at"], data["closes_at"]
            if opens_at is None or closes_at is None:
                raise forms.ValidationError("请填写开放时间和关门时间，或选择全天开放。")
            if opens_at == closes_at:
                raise forms.ValidationError("开放时间和关门时间须不同。")
        return data


class CampusForm(forms.ModelForm):
    class Meta:
        model = Campus
        fields = ("code", "name")
        labels = {"code": "园区代码", "name": "园区名称"}


class BuildingForm(forms.ModelForm):
    # 选项是园区而非楼栋：BuildingChoiceField 的标签会读取 building.campus，不能用于此字段
    campus = forms.ModelChoiceField(
        queryset=Campus.objects.order_by("code"), label="所属园区", empty_label="选择园区"
    )

    class Meta:
        model = Building
        fields = ("campus", "code", "name")
        labels = {"code": "楼栋代码", "name": "楼栋名称"}


class LaundryRoomForm(forms.ModelForm):
    building = BuildingChoiceField(
        queryset=Building.objects.select_related("campus").order_by("campus__code", "code"),
        label="所属楼栋",
        empty_label="选择楼栋",
    )

    class Meta:
        model = LaundryRoom
        fields = ("building", "code", "name")
        labels = {"code": "洗衣房代码", "name": "洗衣房名称"}
