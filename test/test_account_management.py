from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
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

    def post_import(self, client, content, *, name="accounts.csv", **extra):
        if isinstance(content, str):
            content = content.encode("utf-8")
        data = {
            "intent": "import",
            "csv_file": SimpleUploadedFile(name, content, content_type="text/csv"),
        }
        if client.cookies.get(settings.CSRF_COOKIE_NAME):
            data["csrfmiddlewaretoken"] = client.cookies[settings.CSRF_COOKIE_NAME].value
        return client.post(self.list_url, data, **extra)

    def test_batch_import_enforces_file_size_in_bytes(self):
        client = self.logistics_client(csrf=True)
        # 用空白行补齐文件，保留多字节角色名以区分字节数和字符数。
        content = (
            "username,role,password\n"
            f"size_limit,学生,{INITIAL_PASSWORD}\n"
        ).encode("utf-8").ljust(64 * 1024, b" ")
        users = get_user_model().objects
        before = users.count()

        response = self.post_import(client, content + b" ")
        self.assertContains(response, "CSV 文件不能超过 64 KB")
        self.assertNotContains(response, INITIAL_PASSWORD)
        self.assertEqual(users.count(), before)
        self.assertFalse(AccountChange.objects.exists())

        response = self.post_import(client, content, follow=True)
        self.assertContains(response, "已批量导入 1 个账号")
        self.assertEqual(users.count(), before + 1)
        student = users.get(username="size_limit")
        self.assertEqual(get_role(student), Role.STUDENT)
        change = AccountChange.objects.get()
        self.assertEqual(change.actor, self.logistics)
        self.assertEqual(change.target, student)
        self.assertEqual(change.action, AccountChange.Action.CREATE)

    def test_batch_import_accepts_fifty_accounts_with_blank_lines(self):
        client = self.logistics_client(csrf=True)
        usernames = {f"limit_{index:02d}" for index in range(50)}
        content = "username,role,password\n" + "".join(
            f"\n{name},student,{INITIAL_PASSWORD}\n" for name in sorted(usernames)
        )
        response = self.post_import(client, content, follow=True)
        self.assertContains(response, "已批量导入 50 个账号")
        changes = AccountChange.objects.filter(
            actor=self.logistics, action=AccountChange.Action.CREATE, role=Role.STUDENT,
        )
        self.assertCountEqual(changes.values_list("target__username", flat=True), usernames)

    def test_logistics_batch_imports_accounts_with_roles_and_audit(self):
        client = self.logistics_client(csrf=True)
        content = (
            "username,role,password\n"
            f"batch_manager,manager,{INITIAL_PASSWORD}\n"
            f"batch_student1,student,{INITIAL_PASSWORD}\n"
            f"batch_student2,学生,{INITIAL_PASSWORD}\n"
        )
        response = self.post_import(client, content, follow=True)
        self.assertContains(response, "已批量导入 3 个账号")
        expected = {
            "batch_manager": Role.BUILDING_MANAGER,
            "batch_student1": Role.STUDENT,
            "batch_student2": Role.STUDENT,
        }
        user_model = get_user_model()
        for username, role in expected.items():
            user = user_model.objects.get(username=username)
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)
            self.assertTrue(user.is_active)
            self.assertEqual(get_role(user), role)
            self.assertTrue(user.check_password(INITIAL_PASSWORD))
            self.assertTrue(
                AccountChange.objects.filter(
                    actor=self.logistics,
                    target=user,
                    action=AccountChange.Action.CREATE,
                    role=role,
                ).exists()
            )
        self.assertEqual(AccountChange.objects.count(), 3)
        page = client.get(self.list_url)
        self.assertContains(page, "batch_manager")
        self.assertContains(page, "batch_student1")
        self.assertContains(page, "batch_student2")
        self.assertNotContains(page, INITIAL_PASSWORD)
        self.assertEqual(page.context["import_form"].__class__.__name__, "AccountImportForm")

    def test_batch_import_validation_reports_row_errors_without_partial_writes(self):
        client = self.logistics_client(csrf=True)
        user_model = get_user_model()
        before = user_model.objects.count()

        mixed = (
            "username,role,password\n"
            f"batch_ok,student,{INITIAL_PASSWORD}\n"
            "batch_weak,student,12345678\n"
            f"student,student,{INITIAL_PASSWORD}\n"
            f"batch_role,logistics,{INITIAL_PASSWORD}\n"
            "batch_bad,building_manager,short\n"
        )
        response = self.post_import(client, mixed)
        self.assertEqual(response.status_code, 200)
        errors = response.context["import_form"].errors["csv_file"]
        self.assertTrue(any("第 3 行" in message for message in errors))
        self.assertTrue(any("第 4 行" in message and "已被使用" in message for message in errors))
        self.assertTrue(any("第 5 行" in message for message in errors))
        self.assertTrue(any("第 6 行" in message for message in errors))
        self.assertEqual(user_model.objects.count(), before)
        self.assertFalse(user_model.objects.filter(username__startswith="batch_").exists())
        self.assertFalse(AccountChange.objects.exists())

        in_file_duplicate = (
            "username,role,password\n"
            f"BatchDuplicate,student,{INITIAL_PASSWORD}\n"
            f"batchduplicate,student,{INITIAL_PASSWORD}\n"
        )
        response = self.post_import(client, in_file_duplicate)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            any("第 3 行" in message and "重复" in message
                for message in response.context["import_form"].errors["csv_file"])
        )
        self.assertFalse(user_model.objects.filter(username__istartswith="batchduplicate").exists())
        self.assertEqual(user_model.objects.count(), before)

        for bad_content, expected_text in (
            ("role,username,password\n", "首行"),
            (b"\xff\xfeinvalid", "UTF-8"),
            ("username,role,password\n", "没有可导入"),
            ("username,role,password\njusttwo,student\n", "正好有 3 列"),
        ):
            with self.subTest(expected=expected_text):
                response = self.post_import(client, bad_content)
                self.assertEqual(response.status_code, 200)
                messages = [str(message) for message in response.context["import_form"].errors["csv_file"]]
                self.assertTrue(any(expected_text in message for message in messages), messages)

        too_many = "username,role,password\n" + "".join(
            f"batch_row_{index},student,{INITIAL_PASSWORD}\n" for index in range(51)
        )
        response = self.post_import(client, too_many)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            any("最多导入 50 个账号" in message
                for message in response.context["import_form"].errors["csv_file"])
        )
        self.assertEqual(user_model.objects.count(), before)
        self.assertFalse(AccountChange.objects.exists())

    def test_malformed_csv_quotes_reject_entire_batch(self):
        client = self.logistics_client(csrf=True)
        for suffix in ("", '"extra'):
            with self.subTest(suffix=suffix):
                content = (
                    "username,role,password\n"
                    f"batch_first,student,{INITIAL_PASSWORD}\n"
                    f'batch_second,manager,"{INITIAL_PASSWORD}{suffix}\n'
                    f"batch_last,student,{INITIAL_PASSWORD}\n"
                )
                response = self.post_import(client, content)
                self.assertContains(response, "第 3 行：CSV 格式有误")
                self.assertNotContains(response, INITIAL_PASSWORD)
                self.assertFalse(get_user_model().objects.filter(username__startswith="batch_").exists())
                self.assertFalse(AccountChange.objects.exists())

    def test_quoted_csv_password_preserves_comma_and_escaped_quote(self):
        client = self.logistics_client(csrf=True)
        content = (
            "username,role,password\r\n"
            f'batch_quoted,student,"{INITIAL_PASSWORD},""end"\r\n'
        )
        response = self.post_import(client, content, follow=True)
        self.assertContains(response, "已批量导入 1 个账号")
        user = get_user_model().objects.get(username="batch_quoted")
        self.assertTrue(user.check_password(f'{INITIAL_PASSWORD},"end'))

    def test_batch_import_requires_logistics_and_csrf(self):
        user_model = get_user_model()
        content = f"username,role,password\nbatch_blocked,student,{INITIAL_PASSWORD}\n"
        for actor in (self.manager, self.student):
            client = Client()
            client.force_login(actor)
            self.assertEqual(self.post_import(client, content).status_code, 403)
        self.assertFalse(user_model.objects.filter(username="batch_blocked").exists())
        anonymous = Client()
        response = self.post_import(anonymous, content)
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={self.list_url}",
            fetch_redirect_response=False,
        )
        no_csrf = self.logistics_client(csrf=True, fetch=False)
        self.assertEqual(self.post_import(no_csrf, content).status_code, 403)
        self.assertFalse(user_model.objects.filter(username="batch_blocked").exists())
        self.assertFalse(AccountChange.objects.exists())
