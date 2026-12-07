import secrets

from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role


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

    def test_wrong_password_does_not_create_an_authenticated_session(self):
        # FR-01 / SEC-REQ-01
        response = self.sign_in(
            self.client, Role.STUDENT, password=f"{self.password}x"
        )

        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertNotIn(SESSION_KEY, self.client.session)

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
