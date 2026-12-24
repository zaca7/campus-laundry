from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import AccountChange
from accounts.roles import Role, get_role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Campus,
    ManagerAssignmentChange,
)

from .test_queue import account

INITIAL_PASSWORD = "Init-Strong-Pass-2026!"


class AccountManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.logistics = account("logistics", Role.LOGISTICS)
        cls.other_logistics = account("other_logistics", Role.LOGISTICS)
        cls.manager = account("manager", Role.BUILDING_MANAGER)
        cls.student = account("student", Role.STUDENT)
        campus = Campus.objects.create(code="MAIN", name="主校区")
        cls.building = Building.objects.create(campus=campus, code="A", name="宿舍甲栋")
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.building)

    def setUp(self):
        self.list_url = reverse("accounts:account_list")

    def logistics_client(self, *, csrf=False, fetch=True):
        client = Client(enforce_csrf_checks=csrf)
        client.force_login(self.logistics)
        if csrf and fetch:
            client.get(self.list_url)
        return client

    def post_create(self, client, *, username="new_manager", role="building_manager",
                    password1=INITIAL_PASSWORD, password2=None, **extra):
        data = {
            "username": username,
            "role": role,
            "password1": password1,
            "password2": password1 if password2 is None else password2,
        }
        if client.cookies.get(settings.CSRF_COOKIE_NAME):
            data["csrfmiddlewaretoken"] = client.cookies[settings.CSRF_COOKIE_NAME].value
        return client.post(self.list_url, data, **extra)

    def test_logistics_creates_manager_and_student_accounts_with_role_and_audit(self):
        # FR-01 补充：后勤新建楼栋管理员与学生账号
        client = self.logistics_client(csrf=True)
        page = client.get(self.list_url)
        self.assertContains(page, "账号管理")
        self.assertContains(page, "新建账号")
        self.assertContains(page, "楼栋管理员")
        self.assertContains(page, "学生")
        self.assertContains(page, "manager")
        self.assertContains(page, "student")
        self.assertNotContains(page, "other_logistics")
        self.assertNotContains(page, "重置口令")

        response = client.post(
            self.list_url,
            {
                "username": "new_manager",
                "role": "building_manager",
                "password1": INITIAL_PASSWORD,
                "password2": INITIAL_PASSWORD,
                "csrfmiddlewaretoken": client.cookies[settings.CSRF_COOKIE_NAME].value,
            },
            follow=True,
        )
        self.assertContains(response, "账号 new_manager（楼栋管理员）已创建")
        new_manager = get_user_model().objects.get(username="new_manager")
        self.assertFalse(new_manager.is_staff)
        self.assertFalse(new_manager.is_superuser)
        self.assertTrue(new_manager.is_active)
        self.assertEqual(get_role(new_manager), Role.BUILDING_MANAGER)
        self.assertTrue(new_manager.check_password(INITIAL_PASSWORD))
        change = AccountChange.objects.get()
        self.assertEqual(
            (change.actor, change.target, change.action, change.role),
            (self.logistics, new_manager, AccountChange.Action.CREATE, Role.BUILDING_MANAGER),
        )
        self.assertNotIn(INITIAL_PASSWORD, str(change))

        bound = client.post(
            reverse("inventory:manager_assignments"),
            {
                "building": self.building.pk,
                "manager": new_manager.pk,
                "csrfmiddlewaretoken": client.cookies[settings.CSRF_COOKIE_NAME].value,
            },
        )
        self.assertRedirects(bound, reverse("inventory:manager_assignments"), fetch_redirect_response=False)
        self.assertTrue(
            BuildingManagerAssignment.objects.filter(user=new_manager, building=self.building).exists()
        )
        self.assertEqual(ManagerAssignmentChange.objects.get().manager, new_manager)

        new_manager_client = Client()
        login = new_manager_client.post(
            reverse("accounts:login"),
            {"username": "new_manager", "password": INITIAL_PASSWORD},
        )
        self.assertEqual(login.status_code, 302)
        self.assertEqual(new_manager_client.get(reverse("accounts:building_manager")).status_code, 200)

        response = self.post_create(
            client, username="new_student", role="student", password1=INITIAL_PASSWORD
        )
        self.assertRedirects(response, self.list_url, fetch_redirect_response=False)
        new_student = get_user_model().objects.get(username="new_student")
        self.assertEqual(get_role(new_student), Role.STUDENT)
        self.assertEqual(
            AccountChange.objects.filter(target=new_student, action="create").count(), 1
        )
        page = client.get(self.list_url)
        self.assertContains(page, "new_student")
        self.assertContains(page, "授权楼栋")
        self.assertContains(page, "主校区")
        self.assertContains(page, "宿舍甲栋")
        html = page.content.decode()
        manager_start = html.index('id="account-group-building_manager"')
        student_start = html.index('id="account-group-student"')
        self.assertLess(manager_start, student_start)
        manager_block = html[manager_start:html.index("</section>", manager_start)]
        student_block = html[student_start:html.index("</section>", student_start)]
        self.assertIn("manager", manager_block)
        self.assertIn("new_manager", manager_block)
        self.assertIn("楼栋管理员", manager_block)
        self.assertNotIn("student", manager_block)
        self.assertIn("student", student_block)
        self.assertIn("new_student", student_block)
        self.assertIn("学生", student_block)
        self.assertNotIn("new_manager", student_block)

    def test_only_logistics_can_manage_accounts(self):
        # S-13 / S-10：非后勤 403，匿名跳登录
        for role in (Role.BUILDING_MANAGER, Role.STUDENT):
            client = Client()
            actor = self.manager if role == Role.BUILDING_MANAGER else self.student
            client.force_login(actor)
            self.assertEqual(client.get(self.list_url).status_code, 403)
            self.assertEqual(client.post(self.list_url, {"username": "blocked"}).status_code, 403)

        anonymous = Client()
        anonymous_response = anonymous.get(self.list_url)
        self.assertRedirects(
            anonymous_response,
            f"{reverse('accounts:login')}?next={self.list_url}",
            fetch_redirect_response=False,
        )

    def test_create_validation_duplicate_weak_password_and_csrf(self):
        client = self.logistics_client(csrf=True)
        user_model = get_user_model()
        before = user_model.objects.count()

        weak = self.post_create(client, username="weak_user", password1="12345678")
        self.assertEqual(weak.status_code, 200)
        self.assertIn("password1", weak.context["form"].errors)
        mismatch = self.post_create(
            client, username="mismatch_user", password2="Different-Pass-2026!"
        )
        self.assertEqual(mismatch.status_code, 200)
        self.assertIn("password2", mismatch.context["form"].errors)
        duplicate = self.post_create(client, username="student")
        self.assertEqual(duplicate.status_code, 200)
        self.assertIn("username", duplicate.context["form"].errors)
        case_duplicate = self.post_create(client, username="STUDENT")
        self.assertEqual(case_duplicate.status_code, 200)
        self.assertIn("username", case_duplicate.context["form"].errors)
        invalid_role = self.post_create(client, username="role_user", role="logistics")
        self.assertEqual(invalid_role.status_code, 200)
        self.assertIn("role", invalid_role.context["form"].errors)
        invalid_username = self.post_create(client, username="bad name!")
        self.assertEqual(invalid_username.status_code, 200)
        self.assertIn("username", invalid_username.context["form"].errors)

        self.assertEqual(user_model.objects.count(), before)
        self.assertFalse(AccountChange.objects.exists())

        no_csrf = self.logistics_client(csrf=True, fetch=False)
        blocked_create = self.post_create(no_csrf, username="csrf_user")
        self.assertEqual(blocked_create.status_code, 403)
        self.assertFalse(user_model.objects.filter(username="csrf_user").exists())
        self.assertFalse(AccountChange.objects.exists())

    def test_account_list_shows_business_accounts_and_history_without_passwords(self):
        client = self.logistics_client(csrf=True)
        self.post_create(client, username="listed_student", role="student")
        page = client.get(self.list_url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "manager")
        self.assertContains(page, "student")
        self.assertContains(page, "listed_student")
        self.assertContains(page, "新建账号 · listed_student")
        self.assertContains(page, "操作人 logistics")
        self.assertNotContains(page, "other_logistics")
        self.assertNotContains(page, "重置口令")
        self.assertNotContains(page, INITIAL_PASSWORD)
        self.assertEqual(page.context["form"].__class__.__name__, "AccountCreateForm")
