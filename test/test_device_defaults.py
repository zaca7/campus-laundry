from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Campus,
    Device,
    DeviceAction,
    DeviceDefaults,
    DeviceDefaultsChange,
    DeviceOperation,
    DeviceState,
    LaundryRoom,
)

from .test_queue import account


class DeviceDefaultsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        campus = Campus.objects.create(code="MAIN", name="主校区")
        building = Building.objects.create(campus=campus, code="A", name="宿舍甲栋")
        cls.room = LaundryRoom.objects.create(building=building, code="A1", name="甲栋洗衣房")
        cls.device = Device.objects.create(
            room=cls.room, asset_tag="W-A1", name="甲栋洗衣机",
            state=DeviceState.IDLE, is_online=True,
        )
        cls.logistics = account("logistics", Role.LOGISTICS)
        cls.manager = account("manager", Role.BUILDING_MANAGER)
        cls.student = account("student", Role.STUDENT)
        BuildingManagerAssignment.objects.create(user=cls.manager, building=building)

    def setUp(self):
        self.url = reverse("inventory:device_defaults")

    def test_logistics_updates_defaults_and_new_registration_uses_them(self):
        # F-34 / FR-02
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.logistics)
        response = client.get(self.url)
        self.assertContains(response, "全局默认排队参数")
        self.assertContains(response, "默认队列上限")
        defaults = DeviceDefaults.objects.get(pk=1)
        self.assertEqual(
            (defaults.confirm_seconds, defaults.expected_usage_seconds,
             defaults.maintenance_seconds, defaults.queue_limit),
            (600, 1800, 21600, 15),
        )

        payload = {
            "confirm_seconds": 300,
            "expected_usage_seconds": 900,
            "maintenance_seconds": 7200,
            "queue_limit": 8,
        }
        self.assertEqual(client.post(self.url, payload).status_code, 403)
        defaults.refresh_from_db()
        self.assertEqual(defaults.confirm_seconds, 600)

        payload["csrfmiddlewaretoken"] = client.cookies[settings.CSRF_COOKIE_NAME].value
        response = client.post(self.url, payload, follow=True)
        self.assertContains(response, "已保存默认参数")
        self.assertContains(response, "最近修改")
        defaults.refresh_from_db()
        self.assertEqual(
            (defaults.confirm_seconds, defaults.expected_usage_seconds,
             defaults.maintenance_seconds, defaults.queue_limit),
            (300, 900, 7200, 8),
        )
        change = DeviceDefaultsChange.objects.get()
        self.assertEqual(change.actor, self.logistics)
        self.assertEqual(change.previous_confirm_seconds, 600)
        self.assertEqual(change.previous_queue_limit, 15)
        self.assertEqual(change.queue_limit, 8)

        self.device.refresh_from_db()
        self.assertEqual(self.device.confirm_seconds, 600)
        self.assertEqual(self.device.queue_limit, 15)

        create_payload = {
            "room": self.room.pk,
            "asset_tag": "W-NEW",
            "name": "新设备",
            "device_type": "WASHER",
            "csrfmiddlewaretoken": client.cookies[settings.CSRF_COOKIE_NAME].value,
        }
        response = client.post(
            reverse("inventory:device_create"), create_payload, follow=True
        )
        self.assertContains(response, "设备已登记")
        new_device = Device.objects.get(asset_tag="W-NEW")
        self.assertEqual(
            (new_device.confirm_seconds, new_device.expected_usage_seconds,
             new_device.maintenance_seconds, new_device.queue_limit),
            (300, 900, 7200, 8),
        )

    def test_only_logistics_can_view_or_update_defaults(self):
        # SEC-REQ-03
        anonymous = Client()
        self.assertEqual(anonymous.get(self.url).status_code, 302)
        self.assertEqual(anonymous.post(self.url, {"confirm_seconds": 1}).status_code, 302)
        payload = {
            "confirm_seconds": 300,
            "expected_usage_seconds": 900,
            "maintenance_seconds": 7200,
            "queue_limit": 8,
        }
        for user in (self.manager, self.student):
            client = Client()
            client.force_login(user)
            with self.subTest(user=user.username):
                self.assertEqual(client.get(self.url).status_code, 403)
                self.assertEqual(client.post(self.url, payload).status_code, 403)
        defaults = DeviceDefaults.objects.get(pk=1)
        self.assertEqual(defaults.confirm_seconds, 600)
        self.assertFalse(DeviceDefaultsChange.objects.exists())

        list_url = reverse("inventory:device_list")
        for user, visible in (
            (self.logistics, True), (self.manager, False), (self.student, False)
        ):
            client = Client()
            client.force_login(user)
            response = client.get(list_url)
            if visible:
                self.assertContains(response, self.url)
            else:
                self.assertNotContains(response, self.url)

    def test_defaults_validation_and_unchanged_post(self):
        client = Client()
        client.force_login(self.logistics)
        invalid = {
            "confirm_seconds": 0,
            "expected_usage_seconds": -1,
            "maintenance_seconds": "abc",
            "queue_limit": 0,
        }
        response = client.post(self.url, invalid)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["form"].errors), set(invalid))
        defaults = DeviceDefaults.objects.get(pk=1)
        self.assertEqual(
            (defaults.confirm_seconds, defaults.expected_usage_seconds,
             defaults.maintenance_seconds, defaults.queue_limit),
            (600, 1800, 21600, 15),
        )
        self.assertFalse(DeviceDefaultsChange.objects.exists())

        unchanged = {
            "confirm_seconds": 600,
            "expected_usage_seconds": 1800,
            "maintenance_seconds": 21600,
            "queue_limit": 15,
        }
        response = client.post(self.url, unchanged, follow=True)
        self.assertContains(response, "已保存默认参数")
        self.assertFalse(DeviceDefaultsChange.objects.exists())
        self.assertNotContains(response, "最近修改")

    def test_manager_can_update_queue_limit_with_queue_timing(self):
        # FR-11、Q1
        client = Client()
        client.force_login(self.manager)
        url = reverse("inventory:queue_timing", args=[self.device.pk])
        self.assertContains(client.get(url), "队列上限")
        values = {
            "confirm_seconds": 300,
            "expected_usage_seconds": 900,
            "maintenance_seconds": 7200,
            "queue_limit": 5,
        }
        response = client.post(url, values, follow=True)
        self.assertContains(response, "已保存排队时限")
        self.device.refresh_from_db()
        self.assertEqual(
            (self.device.confirm_seconds, self.device.expected_usage_seconds,
             self.device.maintenance_seconds, self.device.queue_limit),
            (300, 900, 7200, 5),
        )
        operation = DeviceOperation.objects.get(action=DeviceAction.QUEUE_TIMING)
        self.assertEqual(operation.actor, self.manager)
        self.assertEqual(operation.previous_timing["queue_limit"], 15)
        self.assertEqual(operation.next_timing, values)

        invalid = client.post(url, {**values, "queue_limit": 0})
        self.assertEqual(invalid.status_code, 200)
        self.assertIn("queue_limit", invalid.context["form"].errors)
        self.device.refresh_from_db()
        self.assertEqual(self.device.queue_limit, 5)
        self.assertEqual(
            DeviceOperation.objects.filter(action=DeviceAction.QUEUE_TIMING).count(), 1
        )
