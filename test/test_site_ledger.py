from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import Building, Campus, LaundryRoom, SiteLedgerChange

from .test_queue import account, equipment


def ledger_url(name, *args):
    return reverse(f"inventory:{name}", args=args)


class SiteLedgerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.logistics = account("ledger-logistics", Role.LOGISTICS)
        cls.manager = account("ledger-manager", Role.BUILDING_MANAGER)
        cls.student = account("ledger-student", Role.STUDENT)
        cls.first, _ = equipment()
        cls.list_url = ledger_url("site_ledger")
        cls.campus_new = ledger_url("site_entry_new", "campus")
        cls.building_new = ledger_url("site_entry_new", "building")
        cls.room_new = ledger_url("site_entry_new", "room")

    def test_logistics_creates_and_edits_with_audit(self):
        # FR-02 / #53 / SEC-REQ-11
        self.client.force_login(self.logistics)
        response = self.client.post(self.campus_new, {"code": "EAST", "name": "东校区"})
        self.assertEqual(response.status_code, 302)
        campus = Campus.objects.get(code="EAST")
        self.assertEqual(campus.name, "东校区")

        building_url = ledger_url("site_entry_new", "building")
        response = self.client.post(
            building_url, {"campus": campus.pk, "code": "E1", "name": "东区一栋"}
        )
        self.assertEqual(response.status_code, 302)
        building = Building.objects.get(code="E1", campus=campus)

        room_url = ledger_url("site_entry_new", "room")
        response = self.client.post(
            room_url, {"building": building.pk, "code": "E101", "name": "东区洗衣房"}
        )
        self.assertEqual(response.status_code, 302)
        room = LaundryRoom.objects.get(code="E101", building=building)

        # 模型默认按时间倒序展示，断言按写入顺序显式排序
        self.assertEqual(
            list(SiteLedgerChange.objects.order_by("pk").values_list("target", flat=True)),
            ["campus", "building", "room"],
        )
        self.assertEqual(
            list(SiteLedgerChange.objects.order_by("pk").values_list("action", flat=True)),
            ["create", "create", "create"],
        )
        self.assertTrue(all(row.operator_id == self.logistics.pk for row in SiteLedgerChange.objects.all()))
        self.assertEqual(SiteLedgerChange.objects.get(target="room").target_id, str(room.pk))
        self.assertIn("E101", SiteLedgerChange.objects.get(target="room").target_label)

        # 编辑：改名写 update 审计；无变化的提交不新增记录
        edit_url = ledger_url("site_entry_edit", "campus", campus.pk)
        response = self.client.post(edit_url, {"code": "EAST", "name": "东校区二期"})
        self.assertEqual(response.status_code, 302)
        campus.refresh_from_db()
        self.assertEqual(campus.name, "东校区二期")
        self.assertEqual(SiteLedgerChange.objects.count(), 4)
        self.assertEqual(SiteLedgerChange.objects.latest("pk").action, "update")

        before = SiteLedgerChange.objects.count()
        self.client.post(edit_url, {"code": "EAST", "name": "东校区二期"})
        self.assertEqual(SiteLedgerChange.objects.count(), before)

        # 列表页展示树与最近变更
        page = self.client.get(self.list_url)
        self.assertContains(page, "E101")
        self.assertContains(page, "最近台账变更")
        self.assertContains(page, "园区修改")

    def test_duplicate_code_rejected_without_audit(self):
        self.client.force_login(self.logistics)
        response = self.client.post(self.campus_new, {"code": "MAIN", "name": "重复主校区"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已存在")
        self.assertEqual(Campus.objects.filter(name="重复主校区").count(), 0)
        self.assertFalse(SiteLedgerChange.objects.exists())

    def test_only_logistics_can_view_or_change(self):
        for user in (self.manager, self.student):
            client = Client()
            client.force_login(user)
            for url in (
                self.list_url,
                self.campus_new,
                ledger_url("site_entry_edit", "campus", self.first.room.building.campus.pk),
            ):
                self.assertEqual(client.get(url).status_code, 403)
            self.assertEqual(client.post(self.campus_new, {"code": "X", "name": "X"}).status_code, 403)
        self.assertEqual(Client().get(self.list_url).status_code, 302)
        self.assertFalse(SiteLedgerChange.objects.exists())
        self.assertEqual(Campus.objects.count(), 1)

    def test_audit_failure_rolls_back(self):
        from inventory.services import save_ledger_entry

        self.client.force_login(self.logistics)
        with patch.object(SiteLedgerChange.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.client.post(self.campus_new, {"code": "WEST", "name": "西校区"})
        self.assertFalse(Campus.objects.filter(code="WEST").exists())
        self.assertFalse(SiteLedgerChange.objects.exists())
