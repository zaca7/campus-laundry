from datetime import time
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError
from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import Building, BuildingManagerAssignment, Campus, Device, LaundryRoom
from site_ledger.models import SiteChange

from .test_queue import account


def form_url(kind, obj=None):
    if obj is None:
        return reverse("inventory:site_create", args=[kind])
    return reverse("inventory:site_edit", args=[kind, obj.pk])


class SiteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = account("sites-staff", Role.LOGISTICS)
        cls.manager = account("sites-manager", Role.BUILDING_MANAGER)
        cls.student = account("sites-student")
        cls.campus = Campus.objects.create(code="C", name="本部")
        cls.a = Building.objects.create(campus=cls.campus, code="A", name="甲楼")
        cls.b = Building.objects.create(campus=cls.campus, code="B", name="乙楼")
        cls.room = LaundryRoom.objects.create(code="R", name="原房间", building=cls.a)
        cls.assignment = BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.a)
        cls.index = reverse("inventory:sites")
        cls.history = reverse("inventory:site_history")

    def setUp(self):
        self.client.force_login(self.staff)

    def test_create_edit_and_register_device(self):
        self.assertContains(self.client.get(reverse("inventory:device_list")), self.index)
        parent = {}
        for kind, model, next_field in (
            ("campus", Campus, "campus"), ("building", Building, "building"),
            ("room", LaundryRoom, None),
        ):
            data = {**parent, "name": "新场地", "code": "N"}
            self.assertRedirects(self.client.post(form_url(kind), data), self.index)
            obj = model.objects.get(code="N")
            event = SiteChange.objects.get(object_id=obj.pk)
            self.assertIsNone(event.before)
            self.assertEqual(event.actor, self.staff)
            self.assertEqual(event.after["parent"], next(iter(parent.values()), None))
            self.assertContains(self.client.get(form_url(kind, obj)), "新场地")
            data.update(name="修改后" + kind, code="NEW")
            self.assertRedirects(self.client.post(form_url(kind, obj), data), self.index)
            obj.refresh_from_db()
            self.assertEqual((obj.code, obj.name), ("NEW", data["name"]))
            parent = {next_field: str(obj.pk)}
        self.assertEqual(SiteChange.objects.count(), 6)
        self.assertEqual((obj.opens_at, obj.closes_at), (time(6), time(23)))
        self.assertContains(self.client.get(reverse("inventory:device_create")), str(obj.pk))

    def test_invalid_and_unchanged_data_leave_no_history(self):
        for kind, obj, parent in (
            ("campus", self.campus, {}), ("building", self.a, {"campus": self.campus.pk}),
            ("room", self.room, {"building": self.a.pk}),
        ):
            data = {**parent, "code": obj.code, "name": obj.name}
            self.client.post(form_url(kind, obj), data)
            invalid = [data, {**data, "code": " "}, {**data, "name": "x" * 101},
                       {**data, "code": "z" * 33}, {**data, "name": ""}]
            if parent:
                invalid.append({**data, next(iter(parent)): uuid4(), "code": "Z"})
            for payload in invalid:
                response = self.client.post(form_url(kind), payload)
                self.assertTrue(response.context["form"].errors)
        self.assertEqual((Campus.objects.count(), Building.objects.count(), LaundryRoom.objects.count()), (1, 2, 1))
        self.assertFalse(SiteChange.objects.exists())

    def test_role_method_and_csrf_boundaries(self):
        url = form_url("room", self.room)
        data = {"name": "越权", "code": "X", "building": self.b.pk}
        client = Client(enforce_csrf_checks=True)
        for path in (self.index, url, form_url("room"), self.history):
            self.assertEqual(client.get(path).status_code, 302)
        client.force_login(self.staff)
        self.assertEqual(client.post(url, data).status_code, 403)
        self.assertEqual(self.client.put(url).status_code, 405)
        for user in (self.manager, self.student):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.index).status_code, 403)
            for path in (url, form_url("room")):
                self.assertEqual(self.client.get(path).status_code, 403)
                self.assertEqual(self.client.post(path, data).status_code, 403)
        self.assertEqual(self.client.get(self.history).status_code, 403)
        self.room.refresh_from_db()
        self.assertEqual(self.room.building, self.a)
        self.assertFalse(SiteChange.objects.exists())

    def test_move_redacts_other_building_and_revokes_device_access(self):
        device = Device.objects.create(room=self.room, asset_tag="TEST", name="测试设备")
        data = {"name": "新房间", "code": "R2", "building": self.b.pk}
        self.client.post(form_url("room", self.room), data)
        event = SiteChange.objects.get()
        self.assertEqual(event.object_id, self.room.pk)
        self.assertEqual(event.before["parent"], str(self.a.pk))
        self.assertEqual(event.after["parent"], str(self.b.pk))
        self.assertContains(self.client.get(self.history), str(self.room.pk))
        self.client.force_login(self.manager)
        response = self.client.get(self.history)
        self.assertContains(response, "原房间")
        self.assertNotContains(response, "新房间")
        self.assertNotContains(response, str(self.b.pk))
        self.assertEqual(self.client.get(reverse("inventory:queue_timing", args=[device.pk])).status_code, 403)
        self.assignment.refresh_from_db()
        self.assertEqual(self.assignment.building, self.a)
        self.assignment.building = self.b
        self.assignment.save()
        response = self.client.get(self.history)
        self.assertContains(response, "新房间")
        self.assertNotContains(response, "原房间")
        self.assertNotContains(response, str(self.a.pk))
        self.assignment.delete()
        self.assertNotContains(self.client.get(self.history), str(self.room.pk))

    def test_audit_failure_rolls_back_and_unique_race_returns_form_error(self):
        url = form_url("campus", self.campus)
        data = {"code": "changed", "name": "更新"}
        with patch.object(SiteChange.objects, "create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                self.client.post(url, data)
        self.campus.refresh_from_db()
        self.assertEqual(self.campus.code, "C")
        with patch.object(Campus, "save", side_effect=IntegrityError):
            self.assertTrue(self.client.post(url, data).context["form"].non_field_errors())
        self.assertFalse(SiteChange.objects.exists())

    def test_csrf_form_allows_same_code_under_different_parent_and_escapes_name(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        url = form_url("room")
        self.assertContains(client.get(url), "csrfmiddlewaretoken")
        data = {"name": "<新房>", "code": self.room.code, "building": self.b.pk}
        response = client.post(url, data, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertRedirects(response, self.index)
        created = LaundryRoom.objects.get(building=self.b)
        self.assertContains(client.get(self.index), "&lt;新房&gt;")
        self.assertContains(client.get(self.history), "&lt;新房&gt;")
        data["building"] = self.a.pk
        response = client.post(form_url("room", created), data,
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertTrue(response.context["form"].errors)
        created.refresh_from_db()
        self.assertEqual(created.building, self.b)
        self.assertEqual(SiteChange.objects.count(), 1)
