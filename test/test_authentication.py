import os
import secrets
from datetime import timedelta
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, SESSION_KEY, get_user_model
from django.contrib.auth.models import Group
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import LoginFailureState
from accounts.roles import Role


class SecretKeySettingsTests(SimpleTestCase):
    def test_secret_key_is_read_from_the_environment(self):
        # S-08 / SEC-REQ-08
        expected = secrets.token_urlsafe(48)
        settings_path = Path(settings.BASE_DIR) / "config" / "settings.py"

        with patch.dict(os.environ, {"DJANGO_SECRET_KEY": expected}):
            loaded_settings = run_path(str(settings_path))

        self.assertTrue(loaded_settings["SECRET_KEY"] == expected)


class AuthenticationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.users = {}
        user_model = get_user_model()
        for role in Role:
            user = user_model.objects.create_user(
                username=f"account_{role.value}", password=cls.password
            )
            user.groups.add(Group.objects.get(name=role))
            cls.users[role] = user

        cls.staff_without_role = user_model.objects.create_user(
            username="staff_without_role", password=cls.password, is_staff=True
        )

    def sign_in(self, client, account_role, **fields):
        return client.post(
            reverse("accounts:login"),
            {
                "username": self.users[account_role].username,
                "password": self.password,
                **fields,
            },
            follow=True,
        )

    def test_test_account_password_is_stored_as_a_hash(self):
        # S-08 / SEC-REQ-08
        user = self.users[Role.STUDENT]
        user.refresh_from_db(fields=["password"])

        self.assertTrue(user.check_password(self.password))
        self.assertFalse(self.password in user.password)

    def test_each_role_signs_in_and_opens_its_dashboard(self):
        # F-01
        for role in Role:
            with self.subTest(role=role):
                client = Client()
                response = self.sign_in(client, role)

                self.assertEqual(
                    response.request["PATH_INFO"], reverse(f"accounts:{role.value}")
                )
                self.assertContains(response, f"{role.label}工作台")
                self.assertEqual(client.session[SESSION_KEY], str(self.users[role].pk))

    def test_successful_login_rotates_the_anonymous_session_key(self):
        # FR-01 / SEC-REQ-01
        initial_key = self.client.session.session_key
        self.assertIsNotNone(initial_key)

        self.sign_in(self.client, Role.STUDENT)

        session = self.client.session
        self.assertNotEqual(session.session_key, initial_key)
        self.assertEqual(session[SESSION_KEY], str(self.users[Role.STUDENT].pk))

    def test_login_requires_a_valid_csrf_token(self):
        # SEC-REQ-07
        client = Client(enforce_csrf_checks=True)
        login_page = client.get(reverse("accounts:login"))
        self.assertContains(login_page, 'name="csrfmiddlewaretoken"')

        self.assertEqual(self.sign_in(client, Role.STUDENT).status_code, 403)
        self.assertNotIn(SESSION_KEY, client.session)

        token = client.cookies[settings.CSRF_COOKIE_NAME].value
        response = self.sign_in(client, Role.STUDENT, csrfmiddlewaretoken=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.session[SESSION_KEY], str(self.users[Role.STUDENT].pk))

    def test_login_rejection_uses_the_same_message_for_unknown_accounts(self):
        # FR-01 / SEC-REQ-01
        wrong_password = f"{self.password}x"
        known = self.sign_in(Client(), Role.STUDENT, password=wrong_password)
        unknown = self.sign_in(
            Client(), Role.STUDENT, username="unknown_account", password=wrong_password
        )

        known_errors = list(known.context["form"].non_field_errors())
        unknown_errors = list(unknown.context["form"].non_field_errors())
        self.assertTrue(known_errors)
        self.assertEqual(unknown_errors, known_errors)

    def test_wrong_password_does_not_create_an_authenticated_session(self):
        # FR-01 / SEC-REQ-01
        response = self.sign_in(
            self.client, Role.STUDENT, password=f"{self.password}x"
        )

        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertNotIn(SESSION_KEY, self.client.session)

    @override_settings(LOGIN_MAX_FAILURES=2, LOGIN_LOCKOUT_SECONDS=600)
    def test_failed_logins_lock_account_across_clients_until_deadline(self):
        student = self.users[Role.STUDENT]
        now = timezone.now()
        wrong = f"{self.password}x"
        with patch("accounts.backends.timezone.now", return_value=now):
            invalid = self.sign_in(Client(), Role.STUDENT, password=wrong)
            with self.assertLogs("accounts.backends", level="WARNING") as audit:
                with self.captureOnCommitCallbacks(execute=True):
                    self.sign_in(Client(), Role.STUDENT, password=wrong)
        state = LoginFailureState.objects.get(user=student)
        self.assertEqual(state.failure_count, 2)
        self.assertEqual(state.locked_until, now + timedelta(minutes=10))
        self.assertIn(f"user_id={student.pk}", audit.output[0])
        self.assertNotIn(wrong, audit.output[0])

        with patch("accounts.backends.timezone.now", return_value=now + timedelta(minutes=9)):
            locked = self.sign_in(self.client, Role.STUDENT)
            self.assertEqual(list(locked.context["form"].non_field_errors()), list(invalid.context["form"].non_field_errors()))
            self.assertNotIn(SESSION_KEY, self.client.session)
            self.sign_in(Client(), Role.LOGISTICS)
        state.refresh_from_db()
        self.assertEqual(state.locked_until, now + timedelta(minutes=10))

        with patch("accounts.backends.timezone.now", return_value=state.locked_until):
            self.sign_in(self.client, Role.STUDENT)
        self.assertEqual(self.client.session[SESSION_KEY], str(student.pk))
        self.assertFalse(LoginFailureState.objects.filter(user=student).exists())

    @override_settings(LOGIN_MAX_FAILURES=2)
    def test_successful_login_resets_consecutive_failures(self):
        student = self.users[Role.STUDENT]
        wrong = f"{self.password}x"
        self.sign_in(Client(), Role.STUDENT, password=wrong)
        self.sign_in(Client(), Role.STUDENT)
        self.assertFalse(LoginFailureState.objects.filter(user=student).exists())
        self.sign_in(Client(), Role.STUDENT, password=wrong)
        state = LoginFailureState.objects.get(user=student)
        self.assertEqual(state.failure_count, 1)
        self.assertIsNone(state.locked_until)

    def test_session_from_previous_backend_still_authenticates(self):
        self.client.force_login(
            self.users[Role.STUDENT], backend="django.contrib.auth.backends.ModelBackend"
        )
        response = self.client.get(reverse("accounts:student"))
        self.assertContains(response, "学生工作台")
        self.assertEqual(self.client.session[BACKEND_SESSION_KEY], "accounts.backends.LoginThrottleBackend")

    def test_inactive_account_does_not_create_an_authenticated_session(self):
        # FR-01 / SEC-REQ-01
        student = self.users[Role.STUDENT]
        student.is_active = False
        student.save(update_fields=["is_active"])

        response = self.sign_in(self.client, Role.STUDENT)

        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_anonymous_requests_redirect_to_login(self):
        # S-01
        for name in ("home", *Role.values):
            with self.subTest(endpoint=name):
                url = reverse(f"accounts:{name}")
                response = self.client.get(url)

                self.assertRedirects(
                    response, f"{reverse('accounts:login')}?next={url}"
                )

    def test_logout_invalidates_the_original_session(self):
        # F-02
        self.sign_in(self.client, Role.STUDENT)
        cookie_name = settings.SESSION_COOKIE_NAME
        original_session = self.client.cookies[cookie_name].value

        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn(SESSION_KEY, self.client.session)

        self.client.cookies[cookie_name] = original_session
        student_url = reverse("accounts:student")
        self.assertRedirects(
            self.client.get(student_url),
            f"{reverse('accounts:login')}?next={student_url}",
        )

    def test_role_is_loaded_from_the_account(self):
        response = self.sign_in(self.client, Role.STUDENT, role=Role.LOGISTICS)

        self.assertEqual(response.request["PATH_INFO"], reverse("accounts:student"))
        for name in ("logistics", "building_manager"):
            with self.subTest(role=name):
                response = self.client.get(reverse(f"accounts:{name}"))
                self.assertEqual(response.status_code, 403)

    def test_staff_flag_without_a_business_group_does_not_grant_access(self):
        self.client.force_login(self.staff_without_role)

        self.assertEqual(self.client.get(reverse("accounts:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:logistics")).status_code, 403)

    def test_multiple_business_groups_do_not_grant_access(self):
        user = self.users[Role.STUDENT]
        user.groups.add(Group.objects.get(name=Role.LOGISTICS))
        self.client.force_login(user)

        self.assertEqual(self.client.get(reverse("accounts:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:logistics")).status_code, 403)

    def test_logout_requires_post_and_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users[Role.STUDENT])
        logout_url = reverse("accounts:logout")

        self.assertEqual(client.get(logout_url).status_code, 405)
        self.assertEqual(client.post(logout_url).status_code, 403)
        self.assertIn(SESSION_KEY, client.session)

        dashboard = client.get(reverse("accounts:student"))
        self.assertContains(dashboard, 'name="csrfmiddlewaretoken"')
        csrf_cookie = client.cookies[settings.CSRF_COOKIE_NAME].value
        response = client.post(logout_url, {"csrfmiddlewaretoken": csrf_cookie})
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn(SESSION_KEY, client.session)
