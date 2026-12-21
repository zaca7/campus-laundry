from django import forms

from inventory.forms import BuildingChoiceField
from inventory.models import Building, Campus, LaundryRoom


class CampusChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, campus):
        return f"{campus.code} · {campus.name}"


class SiteBuildingChoiceField(BuildingChoiceField):
    def label_from_instance(self, building):
        return f"{building.campus.code} · {building.code} · {building.name}"


class CampusForm(forms.ModelForm):
    class Meta:
        model = Campus
        fields = ("code", "name")
        labels = {"code": "代码", "name": "名称"}


class BuildingForm(forms.ModelForm):
    campus = CampusChoiceField(queryset=Campus.objects.order_by("code"), label="所属园区")

    class Meta:
        model = Building
        fields = ("campus", "code", "name")
        labels = {"campus": "所属园区", **CampusForm.Meta.labels}


class RoomForm(forms.ModelForm):
    building = SiteBuildingChoiceField(
        label="所属楼栋",
        queryset=Building.objects.select_related("campus").order_by("campus__code", "code"),
    )

    class Meta:
        model = LaundryRoom
        fields = ("building", "code", "name")
        labels = CampusForm.Meta.labels
