from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role

OLD_PASSWORD = "Old-Pass-2026!"
NEW_PASSWORD = "New-Strong-Pass-2026!"


class PasswordChangeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {}
        user_model = get_user_model()
        for role in Role:
            user = user_model.objects.create_user(
                username=f"pw_{role.value}", password=OLD_PASSWORD
            )
            user.groups.add(Group.objects.get(name=role))
            cls.users[role] = user

    def change_password(self, client, *, old=OLD_PASSWORD, new=NEW_PASSWORD, confirm=None, **extra):
        return client.post(
            reverse("accounts:password_change"),
            {
                "old_password": old,
                "new_password1": new,
                "new_password2": new if confirm is None else confirm,
            },
            **extra,
        )

    def test_each_role_opens_page_and_changes_own_password(self):
        # FR-01 / S-14
        for role in Role:
            with self.subTest(role=role):
                user = self.users[role]
                client = Client()
                client.force_login(user)
                page = client.get(reverse("accounts:password_change"))
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, "修改密码")

                response = self.change_password(client, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "密码已修改")
                user.refresh_from_db()
                self.assertTrue(user.check_password(NEW_PASSWORD))
                self.assertFalse(user.check_password(OLD_PASSWORD))
                self.assertEqual(client.get(reverse(f"accounts:{role.value}")).status_code, 200)

                user.set_password(OLD_PASSWORD)
                user.save(update_fields=["password"])

    def test_wrong_old_password_and_weak_new_password_are_rejected(self):
        # FR-01 / SEC-REQ-01、SEC-REQ-05
        user = self.users[Role.STUDENT]
        client = Client()
        client.force_login(user)

        wrong_old = self.change_password(client, old="Wrong-Pass-2026!")
        self.assertEqual(wrong_old.status_code, 200)
        self.assertIn("old_password", wrong_old.context["form"].errors)

        weak_new = self.change_password(client, new="12345678")
        self.assertEqual(weak_new.status_code, 200)
        self.assertIn("new_password2", weak_new.context["form"].errors)

        mismatch = self.change_password(client, confirm="Another-Pass-2026!")
        self.assertEqual(mismatch.status_code, 200)
        self.assertIn("new_password2", mismatch.context["form"].errors)

        user.refresh_from_db()
        self.assertTrue(user.check_password(OLD_PASSWORD))

    def test_other_sessions_are_invalidated_and_current_session_survives(self):
        # S-14 / SEC-REQ-01
        user = self.users[Role.BUILDING_MANAGER]
        current, other = Client(), Client()
        current.force_login(user)
        other.force_login(user)
        self.assertEqual(other.get(reverse("accounts:building_manager")).status_code, 200)

        response = self.change_password(current)
        self.assertRedirects(response, reverse("accounts:home"), fetch_redirect_response=False)

        self.assertEqual(current.get(reverse("accounts:building_manager")).status_code, 200)
        self.assertEqual(other.get(reverse("accounts:building_manager")).status_code, 302)

        fresh = Client()
        old_login = fresh.post(
            reverse("accounts:login"), {"username": user.username, "password": OLD_PASSWORD}
        )
        self.assertEqual(old_login.status_code, 200)
        new_login = fresh.post(
            reverse("accounts:login"), {"username": user.username, "password": NEW_PASSWORD}
        )
        self.assertEqual(new_login.status_code, 302)

    def test_requires_login_and_csrf(self):
        # S-01 / S-10 / SEC-REQ-07
        response = self.client.get(reverse("accounts:password_change"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:password_change')}",
            fetch_redirect_response=False,
        )
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users[Role.LOGISTICS])
        forked = client.post(
            reverse("accounts:password_change"),
            {
                "old_password": OLD_PASSWORD,
                "new_password1": NEW_PASSWORD,
                "new_password2": NEW_PASSWORD,
            },
        )
        self.assertEqual(forked.status_code, 403)
        self.users[Role.LOGISTICS].refresh_from_db()
        self.assertTrue(self.users[Role.LOGISTICS].check_password(OLD_PASSWORD))
