import secrets
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import Client, TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from accounts.models import AccountChange, LoginAttempt
from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Campus,
    Device,
    DeviceDefaultsChange,
    DeviceOperation,
    DeviceState,
    LaundryRoom,
    RoomHoursChange,
)
from queues.models import QueueEntry, QueueNotification, QueueOperation
from queues.services import advance_device_queue, join_queue

from .test_queue import account

BUSINESS_APPS = ("accounts", "inventory", "queues")
DEVICE, ENTRY, ROOM, ASSIGNMENT = uuid4(), uuid4(), uuid4(), 1
# 全部业务路由及其示例参数。新增路由而未登记在此处时，下面的用例会失败。
ROUTES = {
    "accounts:login_locks": [], "accounts:unlock": [1],
    "accounts:account_list": [], "accounts:reset_account_password": [1],
    "accounts:home": [], "accounts:login": [], "accounts:logout": [],
    "accounts:password_change": [],
    "accounts:logistics": [], "accounts:building_manager": [], "accounts:student": [],
    "inventory:device_list": [], "inventory:device_create": [], "inventory:device_defaults": [],
        "inventory:manager_assignments": [], "inventory:manager_assignment_remove": [ASSIGNMENT],
    "inventory:site_ledger": [], "inventory:site_ledger_history": [],
    "inventory:site_entry_new": ["campus"],
    "inventory:site_entry_edit": ["campus", DEVICE],
    "inventory:room_hours_list": [], "inventory:room_hours": [ROOM],
    "inventory:device_audit": [DEVICE], "inventory:device_queue": [DEVICE],
    "inventory:queue_timing": [DEVICE], "inventory:device_operation": [DEVICE, "report-fault"],
    "queues:join": [DEVICE], "queues:notifications": [], "queues:read_notification": [ASSIGNMENT],
    "queues:cancel": [ENTRY], "queues:confirm": [ENTRY], "queues:transfer": [ENTRY],
}
# 接受 POST 的路由，以及其中同时以 GET 展示表单的那部分。
STATE_CHANGING = {
    "accounts:unlock",
    "accounts:account_list", "accounts:reset_account_password",
    "accounts:login", "accounts:logout", "accounts:password_change",
    "inventory:device_create", "inventory:device_defaults",
        "inventory:manager_assignments", "inventory:manager_assignment_remove", "inventory:queue_timing",
    "inventory:site_entry_new", "inventory:site_entry_edit",
    "inventory:room_hours", "inventory:device_operation", "queues:join", "queues:read_notification",
    "queues:cancel", "queues:confirm", "queues:transfer",
}
FORM_PAGES = {
    "accounts:login", "accounts:password_change", "accounts:account_list",
    "accounts:reset_account_password", "inventory:device_create", "inventory:device_defaults",
        "inventory:manager_assignments", "inventory:queue_timing", "inventory:room_hours",
    "inventory:site_entry_new", "inventory:site_entry_edit",
}


def discovered_routes():
    return {
        f"{entry.namespace}:{pattern.name}"
        for entry in get_resolver().url_patterns
        if isinstance(entry, URLResolver) and entry.namespace in BUSINESS_APPS
        for pattern in entry.url_patterns
        if isinstance(pattern, URLPattern)
    }


class RouteBaselineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.logistics = account("baseline_logistics", Role.LOGISTICS)

    def test_route_inventory_matches_the_url_configuration(self):
        # S-10 / SEC-REQ-07
        self.assertSetEqual(set(ROUTES), discovered_routes())
        self.assertLessEqual(FORM_PAGES, STATE_CHANGING)

    def test_every_business_route_rejects_an_untokened_post(self):
        # S-10 / SEC-REQ-07、T-08
        anonymous = Client(enforce_csrf_checks=True)
        staff = Client(enforce_csrf_checks=True)
        staff.get(reverse("accounts:login"))
        self.assertIn(settings.CSRF_COOKIE_NAME, staff.cookies)
        token = staff.cookies[settings.CSRF_COOKIE_NAME].value

        accepting_posts = set()
        for name, args in sorted(ROUTES.items()):
            with self.subTest(route=name):
                url = reverse(name, args=args)
                self.assertEqual(anonymous.post(url).status_code, 403)
                # 登录后 login_required 放行，只读路由才会由方法装饰器答 405。
                staff.force_login(self.logistics)
                if staff.post(url, {"csrfmiddlewaretoken": token}).status_code != 405:
                    accepting_posts.add(name)
        self.assertCountEqual(accepting_posts, STATE_CHANGING)

    def test_post_only_routes_reject_get_once_signed_in(self):
        # S-10 / SEC-REQ-07
        self.client.force_login(self.logistics)
        for name in sorted(STATE_CHANGING - FORM_PAGES):
            with self.subTest(route=name):
                self.assertEqual(self.client.get(reverse(name, args=ROUTES[name])).status_code, 405)

    def test_form_pages_have_no_write_side_effect_on_get(self):
        # S-10 / SEC-REQ-07：读取操作没有写入副作用
        models = (
            Device, BuildingManagerAssignment, DeviceOperation, DeviceDefaultsChange, RoomHoursChange,
            QueueEntry, QueueOperation, QueueNotification, LoginAttempt, AccountChange,
        )
        self.client.force_login(self.logistics)
        for name in sorted(FORM_PAGES - {"accounts:login"}):
            with self.subTest(route=name):
                before = [model.objects.count() for model in models]
                self.assertIn(self.client.get(reverse(name, args=ROUTES[name])).status_code, (200, 302, 403, 404))
                self.assertEqual([model.objects.count() for model in models], before)

    def test_anonymous_get_never_returns_business_content(self):
        # S-01 / SEC-REQ-01
        for name, args in sorted(ROUTES.items()):
            if name == "accounts:login":
                continue
            with self.subTest(route=name):
                response = self.client.get(reverse(name, args=args))
                # 登出视图先答 405；两者都不返回业务内容。
                self.assertIn(response.status_code, (302, 405))
                if response.status_code == 302:
                    self.assertTrue(response["Location"].startswith(reverse("accounts:login")))


class SecurityBaselineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        campus = Campus.objects.create(code="MAIN", name="主校区")
        building_a = Building.objects.create(campus=campus, code="A", name="甲栋")
        building_b = Building.objects.create(campus=campus, code="B", name="乙栋")
        cls.room_a = LaundryRoom.objects.create(
            building=building_a, code="A1", name="甲一洗衣房", opens_at=None, closes_at=None
        )
        room_b = LaundryRoom.objects.create(building=building_b, code="B1", name="乙一洗衣房")
        cls.device_a = Device.objects.create(
            room=cls.room_a, asset_tag="BASE-A1", name="基线设备", state=DeviceState.IDLE, is_online=True
        )
        cls.device_b = Device.objects.create(
            room=room_b, asset_tag="BASE-B1", name="外楼设备", state=DeviceState.IDLE, is_online=True
        )
        cls.student = account("baseline_student")
        cls.logistics = account("baseline_staff", Role.LOGISTICS)
        cls.manager_a = account("baseline_manager_a", Role.BUILDING_MANAGER)
        cls.manager_b = account("baseline_manager_b", Role.BUILDING_MANAGER)
        BuildingManagerAssignment.objects.create(user=cls.manager_a, building=building_a)
        BuildingManagerAssignment.objects.create(user=cls.manager_b, building=building_b)

    def sign_in(self, client, user, password, **query):
        return client.post(
            f"{reverse('accounts:login')}?{urlencode(query)}",
            {"username": user.username, "password": password},
        )

    def test_every_page_of_each_role_renders(self):
        # 页面渲染冒烟：下拉标签之类的错误只有真正打开页面才暴露，合法提交后的跳转不经过渲染
        campus, building = self.room_a.building.campus, self.room_a.building
        self.assertIsNone(join_queue(self.student, self.device_a.pk))
        shared = [
            ("accounts:password_change", []),
            ("inventory:device_list", []), ("inventory:device_audit", [self.device_a.pk]),
            ("inventory:device_audit", [self.device_a.pk], {"log": "queue"}),
            ("inventory:device_queue", [self.device_a.pk]), ("inventory:room_hours_list", []),
            ("inventory:room_hours", [self.room_a.pk]), ("inventory:site_ledger_history", []),
        ]
        ledger_forms = [("inventory:site_entry_new", [kind]) for kind in ("campus", "building", "room")]
        ledger_forms += [
            ("inventory:site_entry_edit", [kind, obj.pk])
            for kind, obj in (("campus", campus), ("building", building), ("room", self.room_a))
        ]
        expectations = {
            # (用户, 页面, 参数, 查询, 期望状态码)
            self.logistics: [
                (name, args, query[0] if query else {}, 200) for name, args, *query in shared
            ] + [
                (name, args, {}, 200) for name, args in [
                    ("accounts:logistics", []), ("accounts:login_locks", []),
                    ("accounts:account_list", []),
                    ("accounts:reset_account_password", [self.manager_b.pk]),
                    ("inventory:device_create", []), ("inventory:device_defaults", []),
                    ("inventory:manager_assignments", []), ("inventory:site_ledger", []),
                ]
            ] + [(name, args, {}, 200) for name, args in ledger_forms],
            self.manager_a: [
                (name, args, query[0] if query else {}, 200) for name, args, *query in shared
            ] + [
                ("accounts:building_manager", [], {}, 200),
                ("inventory:queue_timing", [self.device_a.pk], {}, 200),
            ],
            self.student: [
                ("accounts:student", [], {}, 200), ("queues:notifications", [], {}, 200),
                ("inventory:device_list", [], {}, 200),
            ],
        }
        for user, checks in expectations.items():
            self.client.force_login(user)
            for name, args, query, expected in checks:
                with self.subTest(role=user.username, page=name, args=args):
                    url = reverse(name, args=args, query=query or None)
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, expected)
                    if name == "inventory:device_list":
                        self.assertContains(response, "inventory/device-auto-refresh.js")
                        self.assertContains(response, 'data-auto-refresh="device-results"')
                        if user is self.student:
                            self.assertContains(response, 'data-auto-refresh="current-queue"')
                            self.assertContains(response, "data-notification-popup")
                        else:
                            self.assertNotContains(response, "data-notification-popup")

    def test_login_redirects_only_to_same_origin_targets(self):
        # S-11 / SEC-REQ-05
        password = secrets.token_urlsafe(24)
        self.student.set_password(password)
        self.student.save(update_fields=["password"])
        for target in (
            "https://evil.example/", "//evil.example/", "/\\evil.example/",
            "javascript:alert(1)", "http://127.0.0.1:8000/",
        ):
            with self.subTest(next=target):
                response = self.sign_in(Client(), self.student, password, next=target)
                self.assertEqual(response.status_code, 302)
                self.assertURLEqual(response["Location"], reverse("accounts:home"))

        notifications = reverse("queues:notifications")
        response = self.sign_in(Client(), self.student, password, next=notifications)
        self.assertURLEqual(response["Location"], notifications)

    def test_markup_in_device_fields_stays_text_on_every_page(self):
        # S-12 / SEC-REQ-06、T-04：设备编号、名称以及由它们拼出的通知
        asset_tag, name = "<img src=x onerror=alert(1)>", "<script>alert(2)</script>"
        self.client.force_login(self.logistics)
        registered = self.client.post(
            reverse("inventory:device_create"),
            {"room": self.room_a.pk, "asset_tag": asset_tag, "name": name, "device_type": "WASHER"},
            follow=True,
        )
        self.assertContains(registered, "设备已登记")
        device = Device.objects.get(asset_tag=asset_tag)
        device.state, device.is_online = DeviceState.IDLE, True
        device.save(update_fields=["state", "is_online"])
        self.assertIsNone(join_queue(self.student, device.pk))
        advance_device_queue(device.pk)

        pages = {}
        self.client.force_login(self.student)
        pages["student device list"] = self.client.get(reverse("inventory:device_list"))
        pages["student notifications"] = self.client.get(reverse("queues:notifications"))
        self.client.force_login(self.logistics)
        pages["staff device list"] = self.client.get(reverse("inventory:device_list"))
        pages["device audit"] = self.client.get(reverse("inventory:device_audit", args=[device.pk]))
        pages["device queue"] = self.client.get(reverse("inventory:device_queue", args=[device.pk]))
        pages["queue audit"] = self.client.get(
            reverse("inventory:device_audit", args=[device.pk], query={"log": "queue"})
        )
        naming_the_device = {"student device list", "student notifications", "staff device list"}
        for label, response in pages.items():
            with self.subTest(page=label):
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, name)
                self.assertNotContains(response, asset_tag)
                if label in naming_the_device:
                    self.assertContains(response, "&lt;script&gt;alert(2)&lt;/script&gt;")
                    self.assertContains(response, "&lt;img src=x onerror=alert(1)&gt;")

    def test_staff_pages_reject_students_and_foreign_managers(self):
        # S-13 / SEC-REQ-03、T-02
        staff_pages = [
            ("inventory:device_audit", [self.device_a.pk]),
            ("inventory:device_queue", [self.device_a.pk]),
            ("inventory:queue_timing", [self.device_a.pk]),
            ("inventory:room_hours", [self.room_a.pk]),
            ("inventory:room_hours_list", []),
            ("inventory:device_create", []),
            ("inventory:manager_assignments", []),
            ("inventory:device_defaults", []),
        ]
        self.client.force_login(self.student)
        for name, args in staff_pages:
            with self.subTest(role="student", route=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403)

        self.client.force_login(self.manager_b)
        for name, args in staff_pages:
            with self.subTest(role="manager of building B", route=name):
                response = self.client.get(reverse(name, args=args))
                if name == "inventory:room_hours_list":
                    self.assertNotContains(response, "甲一洗衣房")
                else:
                    self.assertEqual(response.status_code, 403)
        # 不存在的目标与未授权的目标响应一致，不能据此探测设备是否存在。
        for name in ("inventory:device_audit", "inventory:device_queue", "inventory:queue_timing", "inventory:room_hours"):
            with self.subTest(route=name, target="nonexistent"):
                self.assertEqual(
                    self.client.get(reverse(name, args=[uuid4()])).status_code, 403
                )

    def test_password_change_ends_existing_sessions(self):
        # S-14 / SEC-REQ-01
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("accounts:student")).status_code, 200)
        self.student.set_password(secrets.token_urlsafe(24))
        self.student.save(update_fields=["password"])
        self.assertEqual(self.client.get(reverse("accounts:student")).status_code, 302)

    def test_unknown_host_header_is_rejected(self):
        # S-15 / SEC-REQ-05：ALLOWED_HOSTS 之外的主机名
        response = self.client.get(reverse("accounts:login"), HTTP_HOST="evil.example")
        self.assertEqual(response.status_code, 400)

    def test_business_pages_carry_the_browser_security_headers(self):
        # S-15 / SEC-REQ-06
        self.client.force_login(self.student)
        for name in ("accounts:login", "accounts:student", "accounts:password_change", "inventory:device_list", "queues:notifications"):
            with self.subTest(route=name):
                response = self.client.get(reverse(name), secure=True)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
                self.assertEqual(response.headers.get("Referrer-Policy"), "same-origin")
                self.assertEqual(response.headers.get("Cross-Origin-Opener-Policy"), "same-origin")
                self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
                self.assertIn("frame-ancestors 'none'", response.headers.get("Content-Security-Policy", ""))

    def test_redirect_location_percent_encodes_untrusted_query_values(self):
        # S-15 / SEC-REQ-05：redirect_to_device_list 回显的 building、room 参数
        self.client.force_login(self.manager_a)
        url = reverse("inventory:device_operation", args=[self.device_a.pk, "report-fault"]) + "?" + urlencode({
            "building": "\r\nSet-Cookie: pwned=1",
            "room": "javascript:alert(1)",
        })
        response = self.client.post(url)
        location = response.headers["Location"]
        self.assertEqual(response.status_code, 302)
        self.assertTrue(location.startswith(reverse("inventory:device_list")))
        self.assertNotIn("\r", location)
        self.assertNotIn("\n", location)

    def test_audit_pagination_tolerates_hostile_page_values(self):
        # S-15 / SEC-REQ-05
        self.client.force_login(self.manager_a)
        url = reverse("inventory:device_audit", args=[self.device_a.pk])
        for page in ("abc", "-1", "0", "99999999999999999999999", "1e309", "1;drop"):
            with self.subTest(page=page):
                self.assertEqual(self.client.get(url, {"page": page}).status_code, 200)


class LoginAuditBaselineTests(TestCase):
    def sign_in(self, client, username, password):
        return client.post(
            reverse("accounts:login"), {"username": username, "password": password}, follow=True
        )

    def test_login_audit_rows_never_contain_credentials(self):
        # S-08 / SEC-REQ-08、SEC-REQ-11
        password = secrets.token_urlsafe(24)
        user = account("audited_student")
        user.set_password(password)
        user.save(update_fields=["password"])
        client = Client()
        self.sign_in(client, user.username, f"{password}x")
        self.sign_in(client, user.username, password)

        rows = list(LoginAttempt.objects.order_by("pk"))
        self.assertEqual([row.succeeded for row in rows], [False, True])
        stored = " ".join(
            repr(getattr(row, field.attname)) for row in rows for field in LoginAttempt._meta.concrete_fields
        )
        self.assertNotIn(password, stored)
        self.assertNotIn(client.session.session_key, stored)

    def test_lock_message_does_not_depend_on_the_account_existing(self):
        # S-01 / SEC-REQ-01、T-01：锁定提示不能用来判断账号是否存在
        account("audited_student")
        with patch("accounts.login_security.LOCK_THRESHOLD", 2):
            for username in ("audited_student", "account_nobody_registered"):
                for _ in range(2):
                    self.assertContains(self.sign_in(Client(), username, "wrong-password"), "正确的用户名和密码")
                self.assertContains(self.sign_in(Client(), username, "wrong-password"), "已被临时限制")
