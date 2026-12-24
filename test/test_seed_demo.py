import os
from io import StringIO
from pathlib import Path
from runpy import run_path
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase

from accounts.roles import Role, get_role
from inventory.models import Building, BuildingManagerAssignment, Campus, Device, LaundryRoom
from queues.models import QueueAction, QueueEntry, QueueOperation


class SeedDemoTests(TestCase):
    def test_seed_demo_creates_demo_data_and_can_be_run_again(self):
        # F-27
        variables = {
            f"DEMO_{name}_PASSWORD": token_urlsafe(24)
            for name in ("LOGISTICS", "MANAGER", "STUDENT", "STUDENT2")
        }
        with patch.dict(os.environ, variables, clear=True):
            call_command("seed_demo", stdout=StringIO())

        expected_roles = {
            "demo_logistics": Role.LOGISTICS, "demo_manager": Role.BUILDING_MANAGER,
            "demo_student": Role.STUDENT, "demo_student2": Role.STUDENT,
        }
        accounts = get_user_model().objects.filter(username__in=expected_roles)
        self.assertEqual(
            {account.username: get_role(account) for account in accounts}, expected_roles
        )
        student = accounts.get(username="demo_student")
        self.assertTrue(student.check_password(variables["DEMO_STUDENT_PASSWORD"]))
        self.assertEqual(BuildingManagerAssignment.objects.get().building.code, "A")
        for model, count in ((Campus, 1), (Building, 2), (LaundryRoom, 2), (Device, 2)):
            self.assertEqual(model.objects.count(), count)
        self.assertEqual(
            set(QueueEntry.objects.values_list("student__username", "device__room__building__code")),
            {("demo_student", "A"), ("demo_student2", "A")},
        )

        snapshots = {
            model: list(model.objects.order_by("pk").values())
            for model in (
                get_user_model(), Campus, Building, LaundryRoom, Device,
                BuildingManagerAssignment, QueueEntry, QueueOperation,
            )
        }
        with patch.dict(os.environ, {}, clear=True):
            call_command("seed_demo", stdout=StringIO())
        for model, snapshot in snapshots.items():
            with self.subTest(model=model.__name__):
                self.assertEqual(list(model.objects.order_by("pk").values()), snapshot)
        self.assertEqual(QueueOperation.objects.filter(action=QueueAction.JOIN).count(), 2)

    def test_missing_demo_password_rolls_back_initialization(self):
        with patch.dict(os.environ, {"DEMO_LOGISTICS_PASSWORD": token_urlsafe(24)}, clear=True):
            with self.assertRaisesMessage(CommandError, "DEMO_MANAGER_PASSWORD"):
                call_command("seed_demo", stdout=StringIO())

        self.assertFalse(get_user_model().objects.filter(username__startswith="demo_").exists())
        self.assertFalse(Device.objects.exists())

    def test_ecs_bootstrap_preserves_existing_fixture_layout(self):
        script = Path(__file__).resolve().parents[1] / "release/ecs/bootstrap_test_data.py"
        variables = {
            f"DEMO_{name}_PASSWORD": token_urlsafe(24)
            for name in ("LOGISTICS", "MANAGER", "STUDENT", "STUDENT2")
        }
        with patch.dict(os.environ, variables, clear=True):
            run_path(str(script))
        with patch.dict(os.environ, {}, clear=True):
            run_path(str(script))

        expected_usernames = {"logistics", "manager", "student1", "student2"}
        self.assertEqual(
            set(get_user_model().objects.values_list("username", flat=True)), expected_usernames
        )
        self.assertTrue(
            get_user_model().objects.get(username="student1").check_password(
                variables["DEMO_STUDENT_PASSWORD"]
            )
        )
        self.assertTrue(Campus.objects.filter(code="ECS_TEST").exists())
        self.assertEqual(
            set(Device.objects.values_list("asset_tag", flat=True)), {"ECS-A-W01", "ECS-B-W01"}
        )
        assignment = BuildingManagerAssignment.objects.get()
        self.assertEqual((assignment.user.username, assignment.building.code), ("manager", "A"))
        self.assertFalse(QueueEntry.objects.exists())
