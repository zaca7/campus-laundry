from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role
from config.middleware import BUSINESS_CONTENT_SECURITY_POLICY


class ContentSecurityPolicyTests(TestCase):
    def test_csp_is_present_on_login_and_student_pages(self):
        responses = [self.client.get(reverse("accounts:login"), secure=True)]
        student = get_user_model().objects.create_user(username="csp-student")
        student.groups.add(Group.objects.get(name=Role.STUDENT))
        self.client.force_login(student)
        responses.extend(
            self.client.get(reverse(route), secure=True)
            for route in ("accounts:student", "inventory:device_list", "queues:notifications")
        )

        for response in responses:
            with self.subTest(path=response.request["PATH_INFO"]):
                self.assertEqual(response.status_code, 200)
                policy = response["Content-Security-Policy"]
                self.assertIn("script-src 'self'", policy)
                self.assertIn("style-src 'self'", policy)
                self.assertIn("img-src 'self' data:", policy)
                self.assertIn("object-src 'none'", policy)
                self.assertIn("base-uri 'none'", policy)
                self.assertIn("frame-ancestors 'none'", policy)
                self.assertIn("form-action 'self'", policy)
                self.assertNotIn("'unsafe-inline'", policy)
                self.assertEqual(response["X-Frame-Options"], "DENY")

    def test_admin_routes_are_removed(self):
        for path in ("/admin/", "/admin/login/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path, secure=True).status_code, 404)

    def test_html_errors_and_login_have_one_policy(self):
        for path, host, status in (
            ("/missing/", "testserver", 404),
            ("/login/", "invalid.invalid", 400),
            ("/login/", "testserver", 200),
        ):
            with self.subTest(status=status):
                response = self.client.get(path, HTTP_HOST=host, secure=True)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response["Content-Security-Policy"], BUSINESS_CONTENT_SECURITY_POLICY)
                self.assertEqual(response["X-Frame-Options"], "DENY")
