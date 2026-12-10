from secrets import token_urlsafe
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.forms.models import model_to_dict
from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Campus,
    Device,
    DeviceAction,
    DeviceOperation,
    DeviceState,
    LaundryRoom,
)


def create_account(username, role):
    user = get_user_model().objects.create_user(username=username)
    user.groups.add(Group.objects.get(name=role))
    return user


class DeviceViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        campus = Campus.objects.create(code="MAIN", name="主校区")
        cls.building_a = Building.objects.create(campus=campus, code="A", name="宿舍甲栋")
        cls.building_b = Building.objects.create(campus=campus, code="B", name="宿舍乙栋")
        cls.room_a = LaundryRoom.objects.create(building=cls.building_a, code="A1", name="甲一洗衣房")
        cls.room_a2 = LaundryRoom.objects.create(building=cls.building_a, code="A2", name="甲二洗衣房")
        cls.room_b = LaundryRoom.objects.create(building=cls.building_b, code="B1", name="乙一洗衣房")
        cls.device_a = Device.objects.create(
            room=cls.room_a, asset_tag="W-A1", name="甲一在线设备", state=DeviceState.IDLE, is_online=True
        )
        cls.device_a2 = Device.objects.create(
            room=cls.room_a2, asset_tag="W-A2", name="甲二在线设备", state=DeviceState.IDLE, is_online=True
        )
        cls.device_b = Device.objects.create(
            room=cls.room_b, asset_tag="W-B1", name="乙一在线设备", state=DeviceState.IDLE, is_online=True
        )
        cls.offline = Device.objects.create(room=cls.room_a, asset_tag="W-A3", name="甲一下线设备")
        cls.student = create_account("student", Role.STUDENT)
        cls.logistics = create_account("logistics", Role.LOGISTICS)
        cls.manager_a = create_account("manager-a", Role.BUILDING_MANAGER)
        cls.manager_b = create_account("manager-b", Role.BUILDING_MANAGER)
        BuildingManagerAssignment.objects.create(user=cls.manager_a, building=cls.building_a)
        BuildingManagerAssignment.objects.create(user=cls.manager_b, building=cls.building_b)

    @staticmethod
    def operation_url(device, action):
        return reverse("inventory:device_operation", args=[device.pk, action])

    def test_student_filters_online_devices_by_building_and_room(self):
        # F-04
        self.client.force_login(self.student)
        url = reverse("inventory:device_list")
        building = self.client.get(url, {"building": self.building_a.pk})
        self.assertContains(building, self.device_a.name)
        self.assertContains(building, self.device_a2.name)
        self.assertNotContains(building, self.device_b.name)

        for filters in ({"room": self.room_a.pk}, {"building": self.building_a.pk, "room": self.room_a.pk}):
            with self.subTest(filters=filters):
                response = self.client.get(url, filters)
                self.assertContains(response, self.device_a.name)
                self.assertNotContains(response, self.device_a2.name)
                self.assertNotContains(response, self.device_b.name)
                self.assertNotContains(response, self.offline.name)
                self.assertNotContains(response, "临时下线")

        mismatch = self.client.get(url, {"building": self.building_a.pk, "room": self.room_b.pk})
        self.assertContains(mismatch, "请选择该楼栋内的洗衣房", status_code=400)

    def test_device_filters_bind_location_values_as_query_parameters(self):
        # S-05 / SEC-REQ-05
        self.client.force_login(self.student)
        url = reverse("inventory:device_list")
        device_table = connection.ops.quote_name(Device._meta.db_table)
        statements = []

        def capture_device_queries(execute, sql, params, many, context):
            if sql.startswith("SELECT") and device_table in sql:
                statements.append((sql, params or ()))
            return execute(sql, params, many, context)

        for field, location in (("building", self.building_a), ("room", self.room_a)):
            with self.subTest(field=field):
                statements.clear()
                parameter = location._meta.pk.get_db_prep_value(location.pk, connection)
                with connection.execute_wrapper(capture_device_queries):
                    response = self.client.get(url, {field: location.pk})

                self.assertContains(response, self.device_a.name)
                self.assertNotContains(response, self.device_b.name)
                self.assertTrue(any(parameter in params for _, params in statements))
                for sql, _ in statements:
                    self.assertNotIn(str(location.pk), sql)
                    self.assertNotIn(location.pk.hex, sql)

    def test_invalid_filter_values_do_not_return_devices_or_change_data(self):
        # S-05 / SEC-REQ-05
        self.client.force_login(self.student)
        url = reverse("inventory:device_list")
        devices = Device.objects.order_by("pk").values()
        original_devices = list(devices)

        missing_id = uuid4()
        for filters, expected_status in (
            ({"building": "not-a-uuid"}, 400),
            ({"building": self.building_a.pk, "room": "not-a-uuid"}, 400),
            ({"building": missing_id}, 403),
            ({"building": self.building_a.pk, "room": missing_id}, 403),
        ):
            with self.subTest(filters=filters):
                response = self.client.get(url, filters)

                self.assertEqual(response.status_code, expected_status)
                for device in original_devices:
                    self.assertNotContains(
                        response, device["name"], status_code=expected_status
                    )
                self.assertEqual(list(devices.all()), original_devices)
                self.assertFalse(DeviceOperation.objects.exists())

    def test_device_name_with_markup_characters_is_rendered_as_text(self):
        # S-06 / SEC-REQ-06
        self.device_a.name = "校园 <快洗> & 烘干"
        self.device_a.save(update_fields=["name"])
        self.client.force_login(self.student)

        response = self.client.get(reverse("inventory:device_list"))

        self.assertContains(response, "校园 &lt;快洗&gt; &amp; 烘干")
        self.assertNotContains(response, self.device_a.name)

    def test_manager_view_and_filter_choices_are_scoped_to_assignments(self):
        self.client.force_login(self.manager_a)
        url = reverse("inventory:device_list")
        response = self.client.get(url)
        self.assertContains(response, self.device_a.name)
        self.assertContains(response, self.offline.name)
        self.assertNotContains(response, self.device_b.name)
        self.assertNotContains(response, self.building_b.name)
        self.assertNotContains(response, self.room_b.name)
        for filters in ({"building": self.building_b.pk}, {"room": self.room_b.pk}):
            with self.subTest(filters=filters):
                self.assertEqual(self.client.get(url, filters).status_code, 403)

        BuildingManagerAssignment.objects.filter(user=self.manager_a).delete()
        response = self.client.get(url)
        self.assertContains(response, "没有可查看的设备")
        self.assertNotContains(response, self.building_a.name)
        url = self.operation_url(self.device_a, DeviceAction.REPORT_FAULT)
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_same_operation_succeeds_for_home_manager_and_other_roles_cannot_change_record(self):
        # F-05, S-02, S-03
        url = self.operation_url(self.device_a, DeviceAction.REPORT_FAULT)
        self.client.force_login(self.manager_a)
        response = self.client.post(f"{url}?room={self.room_a.pk}", follow=True)
        self.assertContains(response, "报修成功")
        self.assertContains(response, "检修中")
        self.assertEqual(response.request["QUERY_STRING"], f"room={self.room_a.pk}")
        self.device_a.refresh_from_db()
        self.assertEqual(self.device_a.state, DeviceState.MAINTENANCE)
        self.assertEqual(DeviceOperation.objects.get().actor, self.manager_a)

        before = model_to_dict(self.device_a), self.device_a.updated_at
        restore_url = self.operation_url(self.device_a, DeviceAction.RESTORE)
        for user in (self.manager_b, self.student, self.logistics):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.post(url).status_code, 403)
                self.assertEqual(self.client.post(restore_url).status_code, 403)
                self.device_a.refresh_from_db()
                self.assertEqual((model_to_dict(self.device_a), self.device_a.updated_at), before)
                self.assertEqual(DeviceOperation.objects.count(), 1)

    def test_same_manager_can_report_a_fault_only_in_assigned_building(self):
        # F-05 / S-02 / SEC-REQ-03
        self.client.force_login(self.manager_a)
        other_device_before = model_to_dict(self.device_b), self.device_b.updated_at

        response = self.client.post(
            self.operation_url(self.device_a, DeviceAction.REPORT_FAULT), follow=True
        )
        self.assertContains(response, "报修成功")
        self.device_a.refresh_from_db()
        self.assertEqual(self.device_a.state, DeviceState.MAINTENANCE)
        operation = DeviceOperation.objects.get(device=self.device_a)
        self.assertEqual(operation.actor, self.manager_a)
        self.assertEqual(operation.previous_state, DeviceState.IDLE)
        self.assertEqual(operation.next_state, DeviceState.MAINTENANCE)

        response = self.client.post(
            self.operation_url(self.device_b, DeviceAction.REPORT_FAULT)
        )
        self.assertEqual(response.status_code, 403)
        self.device_b.refresh_from_db()
        self.assertEqual(
            (model_to_dict(self.device_b), self.device_b.updated_at), other_device_before
        )
        self.assertFalse(DeviceOperation.objects.filter(device=self.device_b).exists())

    def test_device_operation_records_only_required_audit_fields(self):
        # S-08 / SEC-REQ-08 / SEC-REQ-11
        password = token_urlsafe(24)
        self.manager_a.set_password(password)
        self.manager_a.save(update_fields=["password"])
        self.client.force_login(self.manager_a)
        session_key = self.client.cookies[settings.SESSION_COOKIE_NAME].value

        response = self.client.post(
            self.operation_url(self.device_a, DeviceAction.REPORT_FAULT)
        )

        self.assertEqual(response.status_code, 302)
        audit = DeviceOperation.objects.values().get(device=self.device_a)
        self.assertEqual(
            audit.keys(),
            {
                "id", "device_id", "actor_id", "action", "previous_state",
                "next_state", "was_online", "is_online", "previous_timing",
                "next_timing", "created_at",
            },
        )
        self.assertIsNone(audit["previous_timing"])
        self.assertIsNone(audit["next_timing"])
        self.assertIsNotNone(audit["created_at"])
        self.assertFalse(any(secret in str(audit) for secret in (password, session_key)))

    def test_offline_online_and_verification_require_the_expected_state(self):
        # F-28
        self.client.force_login(self.manager_a)
        url = self.operation_url(self.device_a, DeviceAction.TAKE_OFFLINE)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.device_a.refresh_from_db()
        self.assertFalse(self.device_a.is_online)
        self.assertEqual(self.device_a.state, DeviceState.IDLE)
        self.assertContains(self.client.post(url, follow=True), "设备当前状态不支持此操作")
        self.assertEqual(DeviceOperation.objects.count(), 1)

        student_client = Client()
        student_client.force_login(self.student)
        device_list = reverse("inventory:device_list")
        self.assertNotContains(student_client.get(device_list), self.device_a.name)

        url = self.operation_url(self.device_a, DeviceAction.BRING_ONLINE)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.device_a.refresh_from_db()
        self.assertTrue(self.device_a.is_online)
        self.assertEqual(self.device_a.state, DeviceState.UNKNOWN)
        self.assertContains(student_client.get(device_list), self.device_a.name)
        self.assertContains(student_client.get(device_list), DeviceState.UNKNOWN.label)

        url = self.operation_url(self.device_a, DeviceAction.VERIFY)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.device_a.refresh_from_db()
        self.assertEqual(self.device_a.state, DeviceState.IDLE)
        audits = DeviceOperation.objects.order_by("pk")
        self.assertEqual(
            list(audits.values_list("action", "previous_state", "next_state", "was_online", "is_online")),
            [
                (DeviceAction.TAKE_OFFLINE, DeviceState.IDLE, DeviceState.IDLE, True, False),
                (DeviceAction.BRING_ONLINE, DeviceState.IDLE, DeviceState.UNKNOWN, False, True),
                (DeviceAction.VERIFY, DeviceState.UNKNOWN, DeviceState.IDLE, True, True),
            ],
        )

    def test_manager_restores_device_from_maintenance(self):
        self.client.force_login(self.manager_a)
        url = self.operation_url(self.device_a, DeviceAction.REPORT_FAULT)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.client.post(url)
        self.assertEqual(DeviceOperation.objects.count(), 1)
        url = self.operation_url(self.device_a, DeviceAction.RESTORE)
        self.assertContains(self.client.post(url, follow=True), "核实并恢复成功")
        self.device_a.refresh_from_db()
        self.assertEqual(self.device_a.state, DeviceState.IDLE)

    def test_logistics_can_toggle_equipment_across_buildings(self):
        self.client.force_login(self.logistics)
        response = self.client.get(reverse("inventory:device_list"))
        self.assertContains(response, self.device_a.name)
        self.assertContains(response, self.device_b.name)
        self.assertNotContains(response, "报修")
        url = self.operation_url(self.device_b, DeviceAction.TAKE_OFFLINE)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.device_b.refresh_from_db()
        self.assertFalse(self.device_b.is_online)

    def test_operation_requires_login_post_and_csrf(self):
        url = self.operation_url(self.device_a, DeviceAction.REPORT_FAULT)
        self.assertEqual(self.client.post(url).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager_a)
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url).status_code, 403)
        self.device_a.refresh_from_db()
        self.assertEqual(self.device_a.state, DeviceState.IDLE)
        self.assertFalse(DeviceOperation.objects.exists())

        client.get(reverse("inventory:device_list"))
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(url, {"csrfmiddlewaretoken": token}).status_code, 302)
