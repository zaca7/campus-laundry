from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role
from config.middleware import BUSINESS_CONTENT_SECURITY_POLICY

from .test_queue import account


class ContentSecurityPolicyTests(TestCase):
    def assert_protected_response(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response["Content-Security-Policy"], BUSINESS_CONTENT_SECURITY_POLICY)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", response["Cache-Control"])

    def test_authenticated_account_pages_protect_html_and_denials(self):
        for role in Role:
            with self.subTest(role=role):
                self.client.force_login(account("headers-" + role.value, role))
                change = self.client.get(reverse("accounts:password_change"), secure=True)
                self.assert_protected_response(change, 200)
                listing = self.client.get(reverse("accounts:account_list"), secure=True)
                self.assert_protected_response(listing, 200 if role == Role.LOGISTICS else 403)
                self.client.logout()

    def test_password_change_error_protects_both_passwords(self):
        self.client.force_login(account("headers-student", Role.STUDENT))
        old, new = token_urlsafe(24), token_urlsafe(24)
        response = self.client.post(
            reverse("accounts:password_change"),
            {"old_password": old, "new_password1": new, "new_password2": new},
            secure=True,
        )
        self.assert_protected_response(response, 200)
        self.assertIn("old_password", response.context["form"].errors)
        self.assertNotIn(old.encode(), response.content)
        self.assertNotIn(new.encode(), response.content)

    def test_account_creation_error_protects_initial_password(self):
        actor = account("headers-logistics", Role.LOGISTICS)
        self.client.force_login(actor)
        initial = token_urlsafe(24)
        response = self.client.post(
            reverse("accounts:account_list"),
            {
                "username": actor.username,
                "role": "student",
                "password1": initial,
                "password2": initial,
            },
            secure=True,
        )
        self.assert_protected_response(response, 200)
        self.assertIn("username", response.context["form"].errors)
        self.assertNotIn(initial.encode(), response.content)

    def test_account_import_error_protects_uploaded_password(self):
        self.client.force_login(account("headers-logistics", Role.LOGISTICS))
        initial = token_urlsafe(24)
        content = f"username,role,password\nnew_user,invalid,{initial}\n"
        response = self.client.post(
            reverse("accounts:account_list"),
            {"intent": "import", "csv_file": SimpleUploadedFile("accounts.csv", content.encode())},
            secure=True,
        )
        self.assert_protected_response(response, 200)
        self.assertIn("csv_file", response.context["import_form"].errors)
        self.assertNotIn(initial.encode(), response.content)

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
