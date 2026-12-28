from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import Building, BuildingManagerAssignment, Campus, Device, LaundryRoom

from .test_queue import account, equipment


class SiteLabelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.logistics = account("label-logistics", Role.LOGISTICS)
        cls.manager = account("label-manager", Role.BUILDING_MANAGER)
        device, _ = equipment()
        cls.room = device.room
        cls.building = cls.room.building

    def setUp(self):
        self.client.force_login(self.logistics)

    def test_site_labels_do_not_repeat_code_already_in_name(self):
        campus = Campus.objects.create(code="X", name="X园区")
        building = Building.objects.create(campus=campus, code="X1", name="X1 号楼")
        room = LaundryRoom.objects.create(building=building, code="R01", name="R01 洗衣房")
        self.assertEqual(campus.display_label, "X园区")
        self.assertEqual(building.location_label, "X园区 · X1 号楼")
        self.assertEqual(room.location_label, "X园区 · X1 号楼 · R01 洗衣房")

    def test_assignment_distinguishes_identical_buildings_across_campuses(self):
        # FR-02 / F-32：楼栋代码仅在园区内唯一。
        campus = Campus.objects.create(code="EAST", name="主校区")
        other = Building.objects.create(campus=campus, code="A", name="宿舍甲栋")
        url = reverse("inventory:manager_assignments")
        page = self.client.get(url)
        for building, code in ((self.building, "MAIN"), (other, "EAST")):
            self.assertContains(
                page,
                f'<option value="{building.pk}">{code} 主校区 · A 宿舍甲栋</option>',
                html=True,
            )
        result = self.client.post(url, {"building": other.pk, "manager": self.manager.pk}, follow=True)
        self.assertEqual(BuildingManagerAssignment.objects.get(user=self.manager).building, other)
        # 当前授权和授权历史都要能核对楼栋。
        self.assertContains(result, "<p>EAST 主校区 · A 宿舍甲栋</p>", count=2, html=True)

    def test_registration_and_filter_distinguish_same_name_rooms(self):
        other = LaundryRoom.objects.create(building=self.building, code="A2", name=self.room.name)
        url = reverse("inventory:device_create")
        page = self.client.get(url)
        for room in (self.room, other):
            self.assertContains(
                page,
                f'<option value="{room.pk}">MAIN 主校区 · A 宿舍甲栋 · {room.code} 一楼洗衣房</option>',
                html=True,
            )
        result = self.client.post(url, {
            "room": other.pk, "asset_tag": "NEW-2", "name": "新设备", "device_type": "WASHER",
        }, follow=True)
        self.assertEqual(Device.objects.get(asset_tag="NEW-2").room, other)
        self.assertContains(
            result,
            '<dd class="device-location"><span>MAIN 主校区</span><span>A 宿舍甲栋 · A2 一楼洗衣房</span></dd>',
            html=True,
        )
        self.assertNotContains(result, "W-A1")
        self.assertContains(
            result,
            f'<option value="{other.pk}" data-building="{self.building.pk}" selected>'
            'MAIN 主校区 · A 宿舍甲栋 · A2 一楼洗衣房</option>',
            html=True,
        )
