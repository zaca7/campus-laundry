from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Campus,
    Device,
    DeviceState,
    DeviceType,
    LaundryRoom,
)
from queues.models import QueueAction, QueueEntry, QueueOperation, QueueState

from .test_queue import account


class UsageLogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        campus = Campus.objects.create(code="MAIN", name="主校区")
        cls.building_a = Building.objects.create(campus=campus, code="A", name="甲栋")
        cls.building_b = Building.objects.create(campus=campus, code="B", name="乙栋")
        cls.room_a = LaundryRoom.objects.create(
            building=cls.building_a, code="A1", name="甲栋洗衣房", opens_at=None, closes_at=None
        )
        cls.room_b = LaundryRoom.objects.create(
            building=cls.building_b, code="B1", name="乙栋洗衣房", opens_at=None, closes_at=None
        )
        cls.device_a1 = Device.objects.create(
            room=cls.room_a, asset_tag="W-A1", name="甲栋旧机", state=DeviceState.IDLE, is_online=True
        )
        cls.device_a2 = Device.objects.create(
            room=cls.room_a, asset_tag="W-A2", name="甲栋新机", state=DeviceState.IDLE, is_online=True
        )
        cls.device_b1 = Device.objects.create(
            room=cls.room_b, asset_tag="W-B1", name="乙栋设备", state=DeviceState.IDLE, is_online=True
        )
        cls.dryer = Device.objects.create(
            room=cls.room_a,
            asset_tag="D-A1",
            name="甲栋烘干机",
            device_type=DeviceType.DRYER,
            state=DeviceState.IDLE,
            is_online=True,
        )
        cls.logistics = account("usage-logistics", Role.LOGISTICS)
        cls.manager = account("usage-manager", Role.BUILDING_MANAGER)
        cls.student1 = account("usage-student1", Role.STUDENT)
        cls.student2 = account("usage-student2", Role.STUDENT)

    def make_entry(self, student, device, *, state, created_at, operations):
        entry = QueueEntry.objects.create(
            student=student, device=device, state=state,
            created_at=created_at, queued_at=created_at,
        )
        for action, previous_state, next_state, occurred_at, actor, extra in operations:
            QueueOperation.objects.create(
                entry=entry,
                actor=actor,
                action=action,
                previous_state=previous_state,
                next_state=next_state,
                created_at=occurred_at,
                **extra,
            )
        return entry

    def test_student_sees_own_records_with_timeline_and_cancellations(self):
        base = timezone.now() - timedelta(days=1)
        completed = self.make_entry(
            self.student1,
            self.device_a1,
            state=QueueState.COMPLETED,
            created_at=base,
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, base, self.student1, {}),
                (QueueAction.CALL, QueueState.WAITING, QueueState.CALLED, base + timedelta(minutes=5), None, {}),
                (QueueAction.CONFIRM, QueueState.CALLED, QueueState.IN_USE, base + timedelta(minutes=10), self.student1, {}),
                (QueueAction.FINISH_USE, QueueState.IN_USE, QueueState.COMPLETED, base + timedelta(minutes=40), None, {}),
            ],
        )
        cancelled = self.make_entry(
            self.student1,
            self.device_b1,
            state=QueueState.CANCELLED,
            created_at=base + timedelta(minutes=1),
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, base + timedelta(minutes=1), self.student1, {}),
                (QueueAction.CANCEL, QueueState.WAITING, QueueState.CANCELLED, base + timedelta(minutes=3), self.student1, {}),
            ],
        )
        active = self.make_entry(
            self.student1,
            self.device_a2,
            state=QueueState.CALLED,
            created_at=base + timedelta(minutes=2),
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, base + timedelta(minutes=2), self.student1, {}),
                (QueueAction.CALL, QueueState.WAITING, QueueState.CALLED, base + timedelta(minutes=4), None, {}),
            ],
        )
        dryer_entry = self.make_entry(
            self.student1,
            self.dryer,
            state=QueueState.CANCELLED,
            created_at=base + timedelta(minutes=7),
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, base + timedelta(minutes=7), self.student1, {}),
                (QueueAction.CANCEL, QueueState.WAITING, QueueState.CANCELLED, base + timedelta(minutes=8), self.student1, {}),
            ],
        )
        other_device = Device.objects.create(
            room=self.room_b, asset_tag="W-B2", name="乙栋其他设备",
            state=DeviceState.IDLE, is_online=True,
        )
        self.make_entry(
            self.student2,
            other_device,
            state=QueueState.WAITING,
            created_at=base + timedelta(minutes=9),
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, base + timedelta(minutes=9), self.student2, {}),
            ],
        )

        self.client.force_login(self.student1)
        url = reverse("inventory:usage_log")
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        for device_name in (completed.device.name, cancelled.device.name, active.device.name, dryer_entry.device.name):
            self.assertContains(response, device_name)
        self.assertContains(response, "已完成")
        self.assertContains(response, "已取消")
        self.assertContains(response, "已叫号待确认")
        self.assertContains(response, "30 分钟")
        self.assertContains(response, "使用到期")
        self.assertContains(response, "取消排队")
        self.assertContains(response, "加入排队")
        self.assertContains(response, "确认使用")
        self.assertContains(response, "查看流程记录")
        self.assertNotContains(response, other_device.name)
        self.assertNotContains(response, self.student2.get_username())

        filtered = self.client.get(url, {"state": QueueState.CANCELLED})
        self.assertContains(filtered, self.device_b1.name)
        self.assertContains(filtered, self.dryer.name)
        self.assertNotContains(filtered, self.device_a1.name)
        self.assertNotContains(filtered, self.device_a2.name)
        self.assertContains(filtered, "清除筛选")

        dryer_filtered = self.client.get(url, {"device_type": DeviceType.DRYER})
        self.assertContains(dryer_filtered, self.dryer.name)
        self.assertNotContains(dryer_filtered, self.device_a1.name)

        invalid = self.client.get(url, {"state": "OTHER"})
        self.assertEqual(invalid.status_code, 400)
        self.assertNotContains(invalid, completed.device.name, status_code=400)

    def test_manager_scope_starts_at_assignment_time_and_excludes_other_buildings(self):
        base = timezone.now() - timedelta(days=2)
        granted_at = base + timedelta(days=1)
        assignment = BuildingManagerAssignment.objects.create(
            user=self.manager, building=self.building_a
        )
        BuildingManagerAssignment.objects.filter(pk=assignment.pk).update(created_at=granted_at)

        old_entry = self.make_entry(
            self.student1,
            self.device_a1,
            state=QueueState.CANCELLED,
            created_at=granted_at - timedelta(hours=1),
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, granted_at - timedelta(hours=1), self.student1, {}),
                (QueueAction.CANCEL, QueueState.WAITING, QueueState.CANCELLED, granted_at - timedelta(minutes=50), self.student1, {}),
            ],
        )
        transfer_time = granted_at + timedelta(hours=1)
        after_entry = self.make_entry(
            self.student1,
            self.device_a2,
            state=QueueState.COMPLETED,
            created_at=transfer_time,
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, transfer_time, self.student1, {}),
                (
                    QueueAction.TRANSFER,
                    QueueState.WAITING,
                    QueueState.WAITING,
                    transfer_time + timedelta(minutes=1),
                    self.manager,
                    {"previous_device": self.device_b1, "next_device": self.device_a2},
                ),
                (QueueAction.CONFIRM, QueueState.WAITING, QueueState.IN_USE, transfer_time + timedelta(minutes=2), self.student1, {}),
                (QueueAction.FINISH_USE, QueueState.IN_USE, QueueState.COMPLETED, transfer_time + timedelta(minutes=32), None, {}),
            ],
        )
        other_entry = self.make_entry(
            self.student2,
            self.device_b1,
            state=QueueState.WAITING,
            created_at=granted_at + timedelta(hours=2),
            operations=[
                (QueueAction.JOIN, "", QueueState.WAITING, granted_at + timedelta(hours=2), self.student2, {}),
            ],
        )

        url = reverse("inventory:usage_log")
        self.client.force_login(self.manager)
        manager_response = self.client.get(url)
        self.assertEqual(manager_response.status_code, 200)
        self.assertContains(manager_response, after_entry.device.name)
        self.assertContains(manager_response, self.student1.get_username())
        self.assertContains(manager_response, "30 分钟")
        self.assertNotContains(manager_response, old_entry.device.name)
        self.assertNotContains(manager_response, old_entry.device.asset_tag)
        self.assertNotContains(manager_response, other_entry.device.name)
        self.assertNotContains(manager_response, other_entry.device.asset_tag)
        self.assertNotContains(manager_response, self.student2.get_username())
        self.assertNotContains(manager_response, self.building_b.name)
        self.assertContains(manager_response, "其他楼栋设备")

        for query in ({"building": self.building_b.pk}, {"room": self.room_b.pk}):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(url, query).status_code, 403)
        self.assertEqual(self.client.get(url, {"state": "OTHER"}).status_code, 400)

        BuildingManagerAssignment.objects.filter(pk=assignment.pk).delete()
        revoked_response = self.client.get(url)
        self.assertEqual(revoked_response.status_code, 200)
        self.assertNotContains(revoked_response, after_entry.device.name)

        self.client.force_login(self.logistics)
        logistics_response = self.client.get(url)
        self.assertEqual(logistics_response.status_code, 200)
        for device_name in (old_entry.device.name, after_entry.device.name, other_entry.device.name):
            self.assertContains(logistics_response, device_name)
        self.assertContains(logistics_response, self.student2.get_username())
        self.assertContains(logistics_response, "乙栋设备")
        self.assertContains(logistics_response, "确认使用")
