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

    def test_parameter_bounds_are_atomic_in_forms_and_database(self):
        from django.db import IntegrityError, transaction

        bounds = {
            "confirm_seconds": (300, 1200), "expected_usage_seconds": (900, 7200),
            "maintenance_seconds": (7200, 43200), "queue_limit": (5, 30),
        }
        lower = {key: pair[0] for key, pair in bounds.items()}
        upper = {key: pair[1] for key, pair in bounds.items()}
        timing = reverse("inventory:queue_timing", args=[self.device.pk])
        for user, url, model, audit in (
            (self.manager, timing, Device, DeviceOperation),
            (self.logistics, self.url, DeviceDefaults, DeviceDefaultsChange),
        ):
            self.client.force_login(user)
            self.client.get(url)
            for values in (lower, upper):
                self.assertEqual(self.client.post(url, values).status_code, 302)
                self.assertEqual(model.objects.values(*bounds).get(), values)
            count = audit.objects.count()
            for key, (lo, hi) in bounds.items():
                for value in (lo - 1, hi + 1, "5.5"):
                    with self.subTest(url=url, key=key, value=value):
                        response = self.client.post(url, {**lower, key: value})
                        self.assertIn(key, response.context["form"].errors)
                        self.assertEqual(model.objects.values(*bounds).get(), upper)
                        self.assertEqual(audit.objects.count(), count)
                        if isinstance(value, int):
                            with self.assertRaises(IntegrityError), transaction.atomic():
                                model.objects.update(**{key: value})

    def test_lower_limit_keeps_queue_until_capacity_is_available(self):
        from queues.models import QueueEntry, QueueState
        from .test_queue import join_url

        self.room.opens_at = self.room.closes_at = None
        self.room.save()
        entries = [
            QueueEntry.objects.create(student=account(f"queued-{i}"), device=self.device)
            for i in range(6)
        ]
        self.client.force_login(self.manager)
        url = reverse("inventory:queue_timing", args=[self.device.pk])
        response = self.client.post(url, {
            "confirm_seconds": 600, "expected_usage_seconds": 1800,
            "maintenance_seconds": 21600, "queue_limit": 5,
        })
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.student)
        queued = self.device.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES)
        for index in range(2):
            self.assertEqual(queued.count(), 6 - index)
            self.assertContains(self.client.post(join_url(self.device), follow=True), "队列已满")
            self.assertFalse(queued.filter(student=self.student).exists())
            entries[index].state = QueueState.CANCELLED
            entries[index].save()
        self.assertEqual(queued.count(), 4)
        self.assertContains(self.client.post(join_url(self.device), follow=True), "已加入排队")
        self.assertEqual(queued.count(), 5)
