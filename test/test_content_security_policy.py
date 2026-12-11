from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role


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

    def test_business_policy_is_scoped_to_the_business_apps(self):
        response = self.client.get(reverse("admin:login"))

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Content-Security-Policy", response.headers)
