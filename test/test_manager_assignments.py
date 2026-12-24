from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    ManagerAssignmentChange,
    Campus,
    Device,
    DeviceState,
    LaundryRoom,
)

from .test_queue import account


class ManagerAssignmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        campus = Campus.objects.create(code="MAIN", name="主校区")
        cls.building_a = Building.objects.create(campus=campus, code="A", name="宿舍甲栋")
        cls.building_b = Building.objects.create(campus=campus, code="B", name="宿舍乙栋")
        room_a = LaundryRoom.objects.create(building=cls.building_a, code="A1", name="甲栋洗衣房")
        room_b = LaundryRoom.objects.create(building=cls.building_b, code="B1", name="乙栋洗衣房")
        cls.device_a = Device.objects.create(
            room=room_a, asset_tag="W-A1", name="甲栋洗衣机", state=DeviceState.IDLE, is_online=True
        )
        cls.device_b = Device.objects.create(
            room=room_b, asset_tag="W-B1", name="乙栋洗衣机", state=DeviceState.IDLE, is_online=True
        )
        cls.logistics = account("logistics", Role.LOGISTICS)
        cls.manager = account("manager", Role.BUILDING_MANAGER)
        cls.student = account("student", Role.STUDENT)

    def setUp(self):
        self.assignments_url = reverse("inventory:manager_assignments")
        self.list_url = reverse("inventory:device_list")

    def test_logistics_binds_manager_and_binding_scopes_list_and_operations(self):
        # F-32 / FR-02, #3
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.logistics)
        response = client.get(self.assignments_url)
        self.assertContains(response, "楼栋授权")
        self.assertContains(response, "尚未绑定楼栋管理员")
        self.assertContains(response, "宿舍乙栋")

        manager_client = Client()
        manager_client.force_login(self.manager)
        response = manager_client.get(self.list_url)
        self.assertNotContains(response, "甲栋洗衣机")
        self.assertNotContains(response, "乙栋洗衣机")

        payload = {"building": self.building_b.pk, "manager": self.manager.pk}
        self.assertEqual(client.post(self.assignments_url, payload).status_code, 403)
        self.assertFalse(BuildingManagerAssignment.objects.exists())

        payload["csrfmiddlewaretoken"] = client.cookies[settings.CSRF_COOKIE_NAME].value
        response = client.post(self.assignments_url, payload, follow=True)
        self.assertContains(response, "已绑定楼栋管理员")
        self.assertContains(response, "已授权管理员")
        self.assertContains(response, "宿舍乙栋")
        assignment = BuildingManagerAssignment.objects.get()
        self.assertEqual(assignment.user, self.manager)
        self.assertEqual(assignment.building, self.building_b)

        response = manager_client.get(self.list_url)
        self.assertContains(response, "乙栋洗衣机")
        self.assertNotContains(response, "甲栋洗衣机")
        fault_url = reverse("inventory:device_operation", args=[self.device_b.pk, "report-fault"])
        self.assertEqual(manager_client.post(fault_url).status_code, 302)
        self.device_b.refresh_from_db()
        self.assertEqual(self.device_b.state, DeviceState.MAINTENANCE)
        other_url = reverse("inventory:device_operation", args=[self.device_a.pk, "report-fault"])
        self.assertEqual(manager_client.post(other_url).status_code, 403)
        self.device_a.refresh_from_db()
        self.assertEqual(self.device_a.state, DeviceState.IDLE)

        remove_url = reverse("inventory:manager_assignment_remove", args=[assignment.pk])
        remove_payload = {"csrfmiddlewaretoken": client.cookies[settings.CSRF_COOKIE_NAME].value}
        response = client.post(remove_url, remove_payload, follow=True)
        self.assertContains(response, "已解除楼栋授权")
        self.assertFalse(BuildingManagerAssignment.objects.exists())
        response = manager_client.get(self.list_url)
        self.assertNotContains(response, "乙栋洗衣机")

    def test_filtered_auto_refresh_after_revocation_denies_access(self):
        # F-32 / FR-03：管理员仍停留在已解除授权的楼栋筛选页。
        assignment = BuildingManagerAssignment.objects.create(user=self.manager, building=self.building_b)
        self.client.force_login(self.manager)
        filters = {"building": self.building_b.pk}
        page = self.client.get(self.list_url, filters)
        self.assertContains(page, self.device_b.name)
        self.assertContains(page, 'data-auto-refresh="device-results"')

        logistics = Client()
        logistics.force_login(self.logistics)
        remove_url = reverse("inventory:manager_assignment_remove", args=[assignment.pk])
        self.assertEqual(logistics.post(remove_url).status_code, 302)
        refresh = self.client.get(self.list_url, filters, HTTP_X_REQUESTED_WITH="auto-refresh")
        self.assertNotContains(refresh, self.device_b.name, status_code=403)
        self.assertNotContains(refresh, self.building_b.name, status_code=403)

    def test_only_logistics_can_open_or_change_assignments(self):
        # SEC-REQ-03, #3
        assignment = BuildingManagerAssignment.objects.create(user=self.manager, building=self.building_a)
        remove_url = reverse("inventory:manager_assignment_remove", args=[assignment.pk])
        for user in (self.manager, self.student):
            client = Client()
            client.force_login(user)
            with self.subTest(user=user.username):
                self.assertEqual(client.get(self.assignments_url).status_code, 403)
                response = client.post(
                    self.assignments_url,
                    {"building": self.building_b.pk, "manager": self.manager.pk},
                )
                self.assertEqual(response.status_code, 403)
                self.assertEqual(client.post(remove_url).status_code, 403)
        self.assertEqual(BuildingManagerAssignment.objects.count(), 1)

        self.assertFalse(ManagerAssignmentChange.objects.exists())
        anonymous = Client()
        self.assertEqual(anonymous.get(self.assignments_url).status_code, 302)
        self.assertEqual(
            anonymous.post(self.assignments_url, {"building": self.building_a.pk}).status_code,
            302,
        )

        logistics_client = Client()
        logistics_client.force_login(self.logistics)
        self.assertContains(logistics_client.get(self.list_url), self.assignments_url)
        manager_client = Client()
        manager_client.force_login(self.manager)
        self.assertNotContains(manager_client.get(self.list_url), self.assignments_url)
        student_client = Client()
        student_client.force_login(self.student)
        self.assertNotContains(student_client.get(self.list_url), self.assignments_url)

    def test_assignment_rejects_non_manager_and_duplicate_bindings(self):
        client = Client()
        client.force_login(self.logistics)
        response = client.post(
            self.assignments_url,
            {"building": self.building_a.pk, "manager": self.student.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("manager", response.context["form"].errors)
        self.assertFalse(ManagerAssignmentChange.objects.exists())
        self.assertFalse(BuildingManagerAssignment.objects.exists())

        payload = {"building": self.building_a.pk, "manager": self.manager.pk}
        response = client.post(self.assignments_url, payload, follow=True)
        self.assertContains(response, "已绑定楼栋管理员")
        response = client.post(self.assignments_url, payload, follow=True)
        self.assertContains(response, "该管理员已绑定此楼栋")
        self.assertEqual(BuildingManagerAssignment.objects.count(), 1)

        self.assertEqual(ManagerAssignmentChange.objects.count(), 1)

    def test_history_survives_removal(self):
        from django.utils import timezone

        self.client.force_login(self.logistics)
        start = timezone.now()
        self.client.post(self.assignments_url, {"building": self.building_a.pk, "manager": self.manager.pk})
        url = reverse("inventory:manager_assignment_remove", args=[BuildingManagerAssignment.objects.get().pk])
        response = self.client.post(url, follow=True)
        self.assertContains(response, "授权历史")
        self.assertContains(response, "授予 · manager")
        self.assertContains(response, "解除 · manager")
        rows = list(response.context["history"])
        self.assertEqual([row.action for row in rows], ["revoke", "grant"])
        for row in rows:
            self.assertTrue(start <= row.created_at <= timezone.now())
            self.assertEqual((row.operator, row.manager, row.building),
                             (self.logistics, self.manager, self.building_a))

    def test_audit_failure_rolls_back_both_changes(self):
        from unittest.mock import patch
        from inventory.services import assign_building_manager, remove_building_manager

        with patch.object(ManagerAssignmentChange.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                assign_building_manager(self.logistics, self.building_a.pk, self.manager.pk)
            self.assertFalse(BuildingManagerAssignment.objects.exists())
            assignment = BuildingManagerAssignment.objects.create(user=self.manager, building=self.building_a)
            with self.assertRaises(RuntimeError):
                remove_building_manager(self.logistics, assignment.pk)
            self.assertTrue(BuildingManagerAssignment.objects.filter(pk=assignment.pk).exists())
            self.assertFalse(ManagerAssignmentChange.objects.exists())

    def test_removal_requires_post_csrf_and_existing_assignment(self):
        # SEC-REQ-07
        assignment = BuildingManagerAssignment.objects.create(user=self.manager, building=self.building_a)
        remove_url = reverse("inventory:manager_assignment_remove", args=[assignment.pk])

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.logistics)
        self.assertEqual(client.get(remove_url).status_code, 405)
        self.assertEqual(client.post(remove_url).status_code, 403)
        self.assertTrue(BuildingManagerAssignment.objects.filter(pk=assignment.pk).exists())

        csrf_ready = Client()
        csrf_ready.force_login(self.logistics)
        missing_url = reverse("inventory:manager_assignment_remove", args=[999999])
        self.assertEqual(csrf_ready.post(missing_url).status_code, 404)
        self.assertEqual(csrf_ready.post(remove_url).status_code, 302)
        self.assertFalse(BuildingManagerAssignment.objects.filter(pk=assignment.pk).exists())
