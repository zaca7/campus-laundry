from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.login_security import lockout_state, record_login_attempt
from accounts.models import LoginAttempt
from accounts.roles import Role

from .test_queue import account


def login_post(client, url, username, password):
    return client.post(
        url, data={"username": username, "password": password}, follow=True
    )


class LoginThrottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="throttled_student", password="right-password-123"
        )
        cls.user.groups.add(Group.objects.get(name=Role.STUDENT.value))
        cls.url = reverse("accounts:login")

    def attempt(self, password):
        return login_post(self.client, self.url, "throttled_student", password)

    def create_lock(self):
        for _ in range(5):
            event = record_login_attempt(self.user.username, user=None, source_ip="127.0.0.1", succeeded=False)
        return event

    def test_expiry_restarts_counter(self):
        event = self.create_lock()
        with patch("accounts.login_security.timezone.now", return_value=event.created_at + timedelta(seconds=599)):
            self.assertTrue(lockout_state(self.user.username)[0])
        with patch("accounts.login_security.timezone.now", return_value=event.created_at + timedelta(seconds=600)):
            self.assertFalse(lockout_state(self.user.username)[0])
            self.attempt("wrong")
            self.assertFalse(lockout_state(self.user.username)[0])
            self.assertContains(self.attempt("right-password-123"), "退出登录")

    def test_unlock_access_audit_and_relogin(self):
        event = self.create_lock()
        page = reverse("accounts:login_locks")
        url = reverse("accounts:unlock", args=[event.pk])
        client = Client(enforce_csrf_checks=True)
        for role in (Role.STUDENT, Role.BUILDING_MANAGER):
            self.client.force_login(account("denied-" + role.value, role))
            self.assertEqual(self.client.get(page).status_code, 403)
            self.assertEqual(self.client.post(url).status_code, 403)
        self.client.logout()
        operator = account("operator", Role.LOGISTICS)
        client.force_login(operator)
        self.assertContains(client.get(page), self.user.username)
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url).status_code, 403)
        self.assertTrue(lockout_state(self.user.username)[0])
        self.assertEqual(client.post(url, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.unlocked_by, operator)
        self.assertIsNotNone(event.unlocked_at)
        self.assertContains(client.get(page), "operator")
        self.assertContains(self.attempt("right-password-123"), "退出登录")

    def test_five_consecutive_failures_lock_correct_password_too(self):
        # S-01 / SEC-REQ-02 / T-01
        for _ in range(5):
            response = self.attempt("wrong-password")
            self.assertContains(response, "正确的用户名和密码")

        response = self.attempt("right-password-123")
        self.assertContains(response, "已被临时限制")
        self.assertNotContains(response, "欢迎")
        # 限制期内新建登录会话数为 0
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_expires_after_ten_minutes(self):
        for _ in range(5):
            self.attempt("wrong-password")
        LoginAttempt.objects.filter(succeeded=False, locked_out=False).update(
            created_at=timezone.now() - timedelta(minutes=11)
        )

        response = self.attempt("right-password-123")
        self.assertContains(response, "退出登录")
        self.assertTrue(LoginAttempt.objects.filter(username="throttled_student", succeeded=True).exists())

    def test_success_resets_the_consecutive_failure_counter(self):
        for _ in range(4):
            self.attempt("wrong-password")
        self.attempt("right-password-123")
        self.client.logout()
        for _ in range(2):
            self.attempt("wrong-password")

        response = self.attempt("right-password-123")
        self.assertContains(response, "退出登录")
        self.assertFalse(
            LoginAttempt.objects.filter(username="throttled_student", locked_out=True).exists()
        )

    def test_blocked_attempts_are_logged_but_not_counted(self):
        for _ in range(5):
            self.attempt("wrong-password")
        self.attempt("right-password-123")  # 被拦下
        self.attempt("right-password-123")  # 仍被拦下

        blocked = LoginAttempt.objects.filter(locked_out=True)
        self.assertEqual(blocked.count(), 2)
        self.assertTrue(all(row.source_ip == "127.0.0.1" for row in LoginAttempt.objects.all()))
        # 计数不含被拦下的尝试：失败仍为 5 条
        self.assertEqual(
            LoginAttempt.objects.filter(succeeded=False, locked_out=False).count(), 5
        )

    def test_audit_records_success_and_failure_rows(self):
        self.attempt("wrong-password")
        self.attempt("right-password-123")

        rows = list(LoginAttempt.objects.order_by("created_at", "pk"))
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0].succeeded)
        self.assertTrue(rows[1].succeeded)
        self.assertEqual(rows[1].user_id, self.user.pk)

    def test_login_audit_uses_last_proxy_address(self):
        self.client.post(
            self.url, {"username": self.user.username, "password": "wrong"},
            HTTP_X_FORWARDED_FOR="203.0.113.7, 192.0.2.4",
        )
        self.assertEqual(LoginAttempt.objects.get().source_ip, "192.0.2.4")
