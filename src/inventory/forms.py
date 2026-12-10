from django import forms

from .models import Device


class BuildingChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, building):
        return f"{building.campus.name} · {building.name}"


class RoomSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            option["attrs"]["data-building"] = str(value.instance.building_id)
        return option


class RoomChoiceField(forms.ModelChoiceField):
    widget = RoomSelect

    def label_from_instance(self, room):
        return f"{room.building.campus.name} · {room.building.name} · {room.name}"


class DeviceFilterForm(forms.Form):
    building = BuildingChoiceField(
        queryset=None, label="楼栋", empty_label="全部楼栋", required=False
    )
    room = RoomChoiceField(
        queryset=None, label="洗衣房", empty_label="全部洗衣房", required=False
    )

    def __init__(self, data, buildings, rooms):
        super().__init__(data)
        self.fields["building"].queryset = buildings
        self.fields["room"].queryset = rooms

    def clean(self):
        cleaned_data = super().clean()
        building = cleaned_data.get("building")
        room = cleaned_data.get("room")
        if building and room and room.building_id != building.pk:
            self.add_error("room", "请选择该楼栋内的洗衣房，或选择全部洗衣房。")
        return cleaned_data


class QueueTimingForm(forms.ModelForm):
    class Meta:
        model = Device
        fields = ("confirm_seconds", "expected_usage_seconds", "maintenance_seconds")
        labels = {
            "confirm_seconds": "确认窗口（秒）",
            "expected_usage_seconds": "预计占用（秒）",
            "maintenance_seconds": "检修保位（秒）",
        }
