from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role
from .test_queue import account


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
