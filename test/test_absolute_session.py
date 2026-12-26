from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import BuildingManagerAssignment
from .test_queue import account, equipment


class AbsoluteSessionTests(TestCase):
    def test_absolute_deadline_even_after_session_write(self):
        student = account("session-student", Role.STUDENT)
        with patch("accounts.sessions.time", return_value=10000):
            self.client.force_login(student)
        url = reverse("accounts:student")
        with patch("accounts.sessions.time", return_value=17199):
            self.assertEqual(self.client.get(url).status_code, 200)
            session = self.client.session
            session["extra"] = True
            session.save()
        old_cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        with patch("accounts.sessions.time", return_value=17200):
            response = self.client.post(reverse("inventory:manager_assignments"))
            self.assertRedirects(response, "/login/?next=/devices/managers/", fetch_redirect_response=False)
            self.client.cookies[settings.SESSION_COOKIE_NAME] = old_cookie
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_no_store_for_each_role_and_error_responses(self):
        for role in Role:
            with self.subTest(role=role):
                self.client.force_login(account("cache-" + role.value, role))
                for response, status in (
                    (self.client.get(reverse("accounts:" + role.value)), 200),
                    (self.client.get("/"), 302),
                    (self.client.post("/"), 405),
                ):
                    self.assertEqual(response.status_code, status)
                    self.assertIn("no-store", response["Cache-Control"])
                if role != Role.LOGISTICS:
                    response = self.client.get(reverse("accounts:logistics"))
                    self.assertEqual(response.status_code, 403)
                    self.assertIn("no-store", response["Cache-Control"])
                self.client.logout()


class BusinessSessionTests(TestCase):
    """F-02 / S-01 / SEC-REQ-01：按角色检查业务响应和旧会话失效。"""

    @classmethod
    def setUpTestData(cls):
        device, _ = equipment()
        room = device.room
        cls.users = {role: account("session-" + role.value, role) for role in Role}
        BuildingManagerAssignment.objects.create(
            user=cls.users[Role.BUILDING_MANAGER], building=room.building
        )
        management = [
            reverse("inventory:device_queue", args=[device.pk]),
            reverse("inventory:device_audit", args=[device.pk]),
            reverse("inventory:device_audit", args=[device.pk]) + "?log=queue",
            reverse("inventory:site_ledger_history"),
        ]
        cls.pages = {
            Role.STUDENT: [reverse("queues:notifications")],
            Role.BUILDING_MANAGER: [
                reverse("inventory:queue_timing", args=[device.pk]),
                *management,
            ],
            Role.LOGISTICS: [
                reverse("accounts:login_locks"),
                reverse("inventory:device_create"),
                reverse("inventory:device_defaults"),
                reverse("inventory:manager_assignments"),
                reverse("inventory:site_ledger"),
                reverse("inventory:room_hours_list"),
                reverse("inventory:room_hours", args=[room.pk]),
                *management,
            ],
        }
        for kind, entry in (("campus", room.building.campus), ("building", room.building), ("room", room)):
            cls.pages[Role.LOGISTICS].extend([
                reverse("inventory:site_entry_new", args=[kind]),
                reverse("inventory:site_entry_edit", args=[kind, entry.pk]),
            ])

    def test_business_pages_are_not_stored_before_deadline(self):
        for role, user in self.users.items():
            with patch("accounts.sessions.time", return_value=10000):
                self.client.force_login(user)
            with patch("accounts.sessions.time", return_value=17199):
                for url in [reverse("inventory:device_list"), *self.pages[role]]:
                    with self.subTest(role=role, url=url):
                        response = self.client.get(url)
                        self.assertEqual(response.status_code, 200)
                        self.assertIn("no-store", response["Cache-Control"])

    def test_logout_and_deadline_invalidate_each_role_session(self):
        cookie = settings.SESSION_COOKIE_NAME
        login = reverse("accounts:login")
        for role, user in self.users.items():
            url = self.pages[role][0]
            for event in ("logout", "timeout"):
                with self.subTest(role=role, event=event):
                    with patch("accounts.sessions.time", return_value=10000):
                        self.client.force_login(user)
                        self.assertEqual(self.client.get(url).status_code, 200)
                        old_cookie = self.client.cookies[cookie].value
                        if event == "logout":
                            response = self.client.post(reverse("accounts:logout"))
                            self.assertRedirects(response, login, fetch_redirect_response=False)
                            self.assertIn("no-store", response["Cache-Control"])
                    if event == "timeout":
                        with patch("accounts.sessions.time", return_value=17200):
                            self.assertRedirects(
                                self.client.get(url), f"{login}?next={url}", fetch_redirect_response=False
                            )
                    # 回到期限内重放，确认旧会话已被删除，而非仅被时间判断拦截。
                    self.client.cookies[cookie] = old_cookie
                    with patch("accounts.sessions.time", return_value=17199):
                        self.assertRedirects(
                            self.client.get(url), f"{login}?next={url}", fetch_redirect_response=False
                        )
