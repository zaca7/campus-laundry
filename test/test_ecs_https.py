"""#48：在 Django 测试库验证 ECS 应用层配置，不连接代理或运行库。"""
import os
import secrets
import sys
from importlib.util import find_spec, module_from_spec
from runpy import run_module
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import LoginAttempt
from config.middleware import BUSINESS_CONTENT_SECURITY_POLICY
from .test_queue import account


HOST = "laundry.example.test"
ORIGIN = f"https://{HOST}"


def load_ecs_settings(**overrides):
    env = {
        "DJANGO_DEBUG": "0",
        "DJANGO_ALLOWED_HOSTS": HOST,
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
        "DJANGO_MYSQL_DATABASE": "unused",
        "DJANGO_MYSQL_USER": "unused",
        "DJANGO_MYSQL_PASSWORD": secrets.token_urlsafe(24),
        **overrides,
    }
    # 基础配置在 Django 启动时已被导入，单独加载一份以便读取本次测试环境。
    spec = find_spec("config.settings")
    base = module_from_spec(spec)
    with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, {"config.settings": base}):
        spec.loader.exec_module(base)
        return run_module("config.settings_ecs")


class EcsSettingsTests(SimpleTestCase):
    def test_deployment_rejects_debug_and_unrestricted_hosts(self):
        for overrides in (
            {"DJANGO_DEBUG": "1"},
            {"DJANGO_ALLOWED_HOSTS": ""},
            {"DJANGO_ALLOWED_HOSTS": " , "},
            {"DJANGO_ALLOWED_HOSTS": f"{HOST},*"},
            {"DJANGO_ALLOWED_HOSTS": ".example.test"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ImproperlyConfigured):
                load_ecs_settings(**overrides)


class ProxyHttpsTests(TestCase):
    def setUp(self):
        config = load_ecs_settings()
        # 仅应用 HTTP 相关项，保留测试运行器创建的数据库和密钥。
        keys = {key for key in config if key.startswith(("SECURE_", "SESSION_COOKIE_", "CSRF_COOKIE_"))}
        keys.update(("ALLOWED_HOSTS", "DEBUG", "MIDDLEWARE"))
        self.enterContext(self.settings(**{key: config[key] for key in keys}))
        self.client = Client(
            enforce_csrf_checks=True, HTTP_HOST=HOST, HTTP_X_FORWARDED_PROTO="https",
            HTTP_X_FORWARDED_FOR="192.0.2.18",
        )
        self.login = reverse("accounts:login")

    def test_http_redirect_and_forwarded_https(self):
        url = self.login + "?next=/devices/"
        response = Client(HTTP_HOST=HOST).get(url)
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], ORIGIN + url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.wsgi_request.is_secure())
        self.assertEqual(response["Strict-Transport-Security"], "max-age=31536000; includeSubDomains; preload")

    def test_error_pages_and_disabled_admin_behind_proxy(self):
        for path, host, status in (
            (self.login, "other.example.test", 400),
            ("/missing/", HOST, 404),
            ("/admin/", HOST, 404),
            ("/admin/login/", HOST, 404),
        ):
            with self.subTest(path=path):
                response = self.client.get(path, HTTP_HOST=host)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response["X-Frame-Options"], "DENY")
                self.assertEqual(response["Content-Security-Policy"], BUSINESS_CONTENT_SECURITY_POLICY)

    def test_login_cookies_csrf_logout_and_session_invalidation(self):
        user = account("https-student")
        password = secrets.token_urlsafe(24)
        user.set_password(password)
        user.save(update_fields=["password"])
        csrf = settings.CSRF_COOKIE_NAME
        session = settings.SESSION_COOKIE_NAME
        self.assertEqual(csrf, "campus_laundry_csrftoken")
        self.assertEqual(session, "campus_laundry_sessionid")
        response = self.client.get(self.login)
        self.assertTrue(response.cookies[csrf]["secure"])
        data = {"username": user.username, "password": password}
        self.assertEqual(self.client.post(self.login, data, HTTP_ORIGIN=ORIGIN).status_code, 403)
        self.assertFalse(LoginAttempt.objects.exists())
        response = self.client.post(
            self.login, data, HTTP_ORIGIN=ORIGIN, HTTP_X_CSRFTOKEN=self.client.cookies[csrf].value,
        )
        self.assertEqual(response.status_code, 302)
        cookie = response.cookies[session]
        self.assertTrue(cookie["secure"])
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(int(cookie["max-age"]), 7200)
        self.assertEqual(LoginAttempt.objects.get().source_ip, "192.0.2.18")
        dashboard = reverse("accounts:student")
        page = self.client.get(dashboard)
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page["Cache-Control"])
        old_session = cookie.value
        response = self.client.post(
            reverse("accounts:logout"), HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self.client.cookies[csrf].value,
        )
        self.assertEqual(response.status_code, 302)
        self.client.cookies[session] = old_session
        self.assertRedirects(self.client.get(dashboard), f"{self.login}?next={dashboard}",
                             fetch_redirect_response=False)

    def test_failed_login_audits_proxy_address_without_creating_session(self):
        self.client.get(self.login)
        response = self.client.post(
            self.login, {"username": "missing-student", "password": secrets.token_urlsafe(24)},
            HTTP_ORIGIN=ORIGIN, HTTP_X_CSRFTOKEN=self.client.cookies[settings.CSRF_COOKIE_NAME].value,
        )
        self.assertEqual(response.status_code, 200)
        attempt = LoginAttempt.objects.get()
        self.assertFalse(attempt.succeeded)
        self.assertEqual(attempt.source_ip, "192.0.2.18")
        self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)

    def test_lockout_blocks_correct_password_over_forwarded_https(self):
        user = account("https-locked")
        password = secrets.token_urlsafe(24)
        user.set_password(password)
        user.save(update_fields=["password"])
        self.client.get(self.login)
        headers = {
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.client.cookies[settings.CSRF_COOKIE_NAME].value,
        }
        for _ in range(5):
            response = self.client.post(
                self.login, {"username": user.username, "password": secrets.token_urlsafe(24)},
                **headers,
            )
            self.assertEqual(response.status_code, 200)
        event = LoginAttempt.objects.get(triggers_lock=True)
        self.assertEqual(event.source_ip, "192.0.2.18")
        response = self.client.post(
            self.login, {"username": user.username, "password": password}, **headers,
        )
        self.assertContains(response, "已被临时限制")
        self.assertNotIn(settings.SESSION_COOKIE_NAME, self.client.cookies)
        self.assertEqual(LoginAttempt.objects.filter(locked_out=True).count(), 1)
        self.assertFalse(LoginAttempt.objects.filter(succeeded=True).exists())
