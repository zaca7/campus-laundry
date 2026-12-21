from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse

from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Campus,
    LaundryRoom,
    SiteLedgerChange,
)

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
        cls.history_url = ledger_url("site_ledger_history")
        cls.campus_new = ledger_url("site_entry_new", "campus")
        cls.building_new = ledger_url("site_entry_new", "building")
        cls.room_new = ledger_url("site_entry_new", "room")
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.first.room.building)
        cls.other_building = Building.objects.create(
            campus=cls.first.room.building.campus, code="ZZ2", name="乙楼"
        )

    def test_logistics_creates_and_edits_with_audit(self):
        # FR-02 / #53 / SEC-REQ-11：快照审计与台账变更同事务
        self.client.force_login(self.logistics)
        response = self.client.post(self.campus_new, {"code": "EAST", "name": "东校区"})
        self.assertEqual(response.status_code, 302)
        campus = Campus.objects.get(code="EAST")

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

        rows = list(SiteLedgerChange.objects.order_by("pk"))
        self.assertEqual([row.target for row in rows], ["campus", "building", "room"])
        self.assertEqual([row.action for row in rows], ["create", "create", "create"])
        self.assertTrue(all(row.operator_id == self.logistics.pk for row in rows))
        self.assertTrue(all(row.before is None for row in rows))
        self.assertEqual([row.object_id for row in rows], [campus.pk, building.pk, room.pk])
        # 园区无楼栋维度；新建时改前侧为空，改后侧落在所属楼栋上
        self.assertEqual([row.old_building_id for row in rows], [None, None, None])
        self.assertEqual([row.new_building_id for row in rows], [None, building.pk, building.pk])
        self.assertEqual(rows[0].after, {"code": "EAST", "name": "东校区", "parent": None})
        self.assertEqual(
            rows[1].after,
            {"code": "E1", "name": "东区一栋", "parent": str(campus.pk)},
        )
        self.assertEqual(
            rows[2].after,
            {"code": "E101", "name": "东区洗衣房", "parent": str(building.pk)},
        )

        # 编辑：改前/改后快照都落审计；无变化的提交不新增记录
        edit_url = ledger_url("site_entry_edit", "campus", campus.pk)
        response = self.client.post(edit_url, {"code": "EAST", "name": "东校区二期"})
        self.assertEqual(response.status_code, 302)
        campus.refresh_from_db()
        self.assertEqual(campus.name, "东校区二期")
        self.assertEqual(SiteLedgerChange.objects.count(), 4)
        update = SiteLedgerChange.objects.latest("pk")
        self.assertEqual(update.action, "update")
        self.assertEqual(update.object_id, campus.pk)
        self.assertEqual(update.before, {"code": "EAST", "name": "东校区", "parent": None})
        self.assertEqual(update.after, {"code": "EAST", "name": "东校区二期", "parent": None})

        before = SiteLedgerChange.objects.count()
        self.client.post(edit_url, {"code": "EAST", "name": "东校区二期"})
        self.assertEqual(SiteLedgerChange.objects.count(), before)

        # 列表页展示树与最近变更（园区行不得因 join 排序重复渲染）
        page = self.client.get(self.list_url)
        self.assertContains(page, "E101")
        self.assertEqual(page.content.decode().count("MAIN 主校区"), 1)
        self.assertContains(page, "最近台账变更")
        self.assertContains(page, "EAST 东校区 → EAST 东校区二期")
        self.assertContains(page, "全部历史")

    def test_duplicate_code_rejected_without_audit(self):
        self.client.force_login(self.logistics)
        response = self.client.post(self.campus_new, {"code": "MAIN", "name": "重复主校区"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已存在")
        self.assertEqual(Campus.objects.filter(name="重复主校区").count(), 0)
        self.assertFalse(SiteLedgerChange.objects.exists())

    def test_only_logistics_can_view_ledger_or_change(self):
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

    def test_manager_history_scoped_and_masked(self):
        # S-17：楼管只看涉及已授权楼栋的变更，且逐侧脱敏
        building = self.first.room.building
        self.client.force_login(self.logistics)
        self.client.post(
            ledger_url("site_entry_edit", "room", self.first.room.pk),
            {"building": building.pk, "code": self.first.room.code, "name": "改名洗衣房"},
        )
        self.client.post(
            ledger_url("site_entry_edit", "building", self.other_building.pk),
            {"campus": building.campus.pk, "code": "ZZ2", "name": "乙楼改名"},
        )
        self.client.post(self.campus_new, {"code": "WEST", "name": "西校区"})
        # 把房间从授权楼栋挪到未授权楼栋：旧楼侧可见改前、新楼侧被遮蔽
        self.client.post(
            ledger_url("site_entry_edit", "room", self.first.room.pk),
            {"building": self.other_building.pk, "code": self.first.room.code, "name": "改名洗衣房"},
        )
        self.assertEqual(SiteLedgerChange.objects.count(), 4)

        client = Client()
        client.force_login(self.manager)
        page = client.get(self.history_url)
        self.assertEqual(page.status_code, 200)
        # 可见：授权楼栋内的改名（双侧都在 A 楼）
        self.assertContains(page, "改名洗衣房")
        # 可见：挪动条目落在 A 楼（旧楼侧），改前快照可见
        self.assertContains(page, "（无权查看）")
        # 不可见：未授权楼栋的改名与园区级变更
        self.assertNotContains(page, "乙楼改名")
        self.assertNotContains(page, "西校区")

        # 后勤看全量；学生 403；匿名 302
        page = self.client.get(self.history_url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "乙楼改名")
        self.assertContains(page, "西校区")
        self.assertEqual(Client().get(self.history_url).status_code, 302)
        student = Client()
        student.force_login(self.student)
        self.assertEqual(student.get(self.history_url).status_code, 403)

    def test_audit_failure_rolls_back(self):
        from inventory.services import save_ledger_entry

        self.client.force_login(self.logistics)
        with patch.object(SiteLedgerChange.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.client.post(self.campus_new, {"code": "WEST", "name": "西校区"})
        self.assertFalse(Campus.objects.filter(code="WEST").exists())
        self.assertFalse(SiteLedgerChange.objects.exists())
