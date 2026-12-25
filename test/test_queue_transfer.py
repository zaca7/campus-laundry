from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.db import connections
from django.forms.models import model_to_dict
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from accounts.roles import Role
from inventory.models import Building, BuildingManagerAssignment, Device, DeviceState, LaundryRoom
from queues.models import QueueAction, QueueEntry, QueueNotification, QueueOperation, QueueState
from queues.services import join_queue, people_ahead, transfer_queue

from .test_queue import account, equipment
from .test_queue_state_machine import at


def transfer_url(entry):
    return reverse("queues:transfer", args=[entry.pk])


class QueueTransferTests(TestCase):
    start = datetime(2026, 12, 10, 9, tzinfo=ZoneInfo("Asia/Shanghai"))

    @classmethod
    def setUpTestData(cls):
        cls.first, cls.second = equipment()
        building = Building.objects.create(
            campus=cls.first.room.building.campus, code="B", name="宿舍乙栋"
        )
        room = LaundryRoom.objects.create(
            building=building, code="B1", name="乙栋洗衣房", opens_at=None, closes_at=None
        )
        cls.other_building = Device.objects.create(
            room=room, asset_tag="W-B1", name="乙栋洗衣机", state=DeviceState.IDLE, is_online=True
        )
        cls.student = account("student")
        cls.other = account("other")
        cls.manager = account("manager", Role.BUILDING_MANAGER)
        cls.outside = account("outside-manager", Role.BUILDING_MANAGER)
        cls.logistics = account("logistics", Role.LOGISTICS)
        cls.multi = account("multi-manager", Role.BUILDING_MANAGER)
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.first.room.building)
        BuildingManagerAssignment.objects.create(user=cls.outside, building=building)
        BuildingManagerAssignment.objects.create(user=cls.multi, building=cls.first.room.building)
        BuildingManagerAssignment.objects.create(user=cls.multi, building=building)

    def setUp(self):
        self.client.force_login(self.student)
        self.manager_client = Client()
        self.manager_client.force_login(self.manager)
        self.multi_client = Client()
        self.multi_client.force_login(self.multi)
        self.logistics_client = Client()
        self.logistics_client.force_login(self.logistics)
        self.list_url = reverse("inventory:device_list")
        self.notifications_url = reverse("queues:notifications")

    def join(self, user, device=None):
        device = device or self.first
        self.assertIsNone(join_queue(user, device.pk))
        return QueueEntry.objects.get(active_student_id=user.pk)

    def audit_url(self, device):
        return f"{reverse('inventory:device_audit', args=[device.pk])}?log=queue"

    def test_manager_moves_a_waiting_record_to_the_tail_and_audits_both_devices(self):
        # F-29, F-26 / FR-09、SEC-REQ-11 / T-06
        with at(self.start):
            entry = self.join(self.student)
            # 下线暂停叫号后，等待记录可能带有剩余确认时间。
            QueueEntry.objects.filter(pk=entry.pk).update(remaining_confirmation=timedelta(minutes=6))
            ahead = self.join(self.other, self.second)
            response = self.manager_client.post(
                transfer_url(entry), {"target_device": self.second.pk}, follow=True
            )
        self.assertContains(response, "已调队")
        entry.refresh_from_db()
        self.assertEqual((entry.state, entry.device_id), (QueueState.WAITING, self.second.pk))
        self.assertGreater(entry.queued_at, ahead.queued_at)
        self.assertEqual(entry.created_at, self.start)
        self.assertIsNone(entry.remaining_confirmation)
        self.assertEqual(QueueEntry.objects.get(active_student_id=self.student.pk), entry)
        self.assertEqual(self.first.queue_entries.count(), 0)
        self.assertEqual(people_ahead(entry), 1)

        operation = QueueOperation.objects.get(action=QueueAction.TRANSFER)
        self.assertEqual(
            (operation.actor, operation.entry, operation.previous_state, operation.next_state),
            (self.manager, entry, QueueState.WAITING, QueueState.WAITING),
        )
        self.assertEqual((operation.previous_device, operation.next_device), (self.first, self.second))
        self.assertEqual(operation.created_at, self.start)
        notice = QueueNotification.objects.get(operation=operation)
        self.assertEqual(notice.operation.entry.student, self.student)
        for text in ("W-A2 · 二号洗衣机", "W-A1 · 一号洗衣机", "第 2 位"):
            self.assertIn(text, notice.message)
        response = self.client.get(self.list_url)
        self.assertContains(response, "二号洗衣机")
        self.assertContains(response, "第 2 位")
        self.assertContains(self.client.get(self.notifications_url), "调至本设备")

        # 调出与调入双方的设备审计都记有这次调队及其前后设备。
        for device in (self.first, self.second):
            with self.subTest(device=device.asset_tag):
                response = self.manager_client.get(self.audit_url(device))
                self.assertContains(response, f"· {self.manager.username} · 调队")
                self.assertContains(response, f"排队学生 {self.student.username}")
                self.assertContains(
                    response,
                    "设备 W-A1 · 一号洗衣机（宿舍甲栋 · 一楼洗衣房）"
                    " → W-A2 · 二号洗衣机（宿舍甲栋 · 一楼洗衣房）",
                )

    def test_transfer_requires_staff_and_authorization_on_both_devices(self):
        # S-09 / FR-09、SEC-REQ-03、D4 / T-02
        entry = self.join(self.student)
        remote = QueueEntry.objects.create(student=account("remote"), device=self.other_building)
        second_before = model_to_dict(self.second), self.second.updated_at
        remote_before = model_to_dict(self.other_building), self.other_building.updated_at
        attempts = [
            (self.student, entry, self.second),
            (self.outside, entry, self.second),
            (self.manager, entry, self.other_building),
            (self.manager, remote, self.second),
            (self.logistics, entry, self.second),
            (self.logistics, remote, self.second),
        ]
        for user, record, target in attempts:
            with self.subTest(user=user.username, record=record.pk):
                client = Client()
                client.force_login(user)
                self.assertEqual(
                    client.post(transfer_url(record), {"target_device": target.pk}).status_code, 403
                )
        for record in (entry, remote):
            record.refresh_from_db()
            self.assertEqual(record.state, QueueState.WAITING)
        self.assertEqual(entry.device_id, self.first.pk)
        self.assertEqual(remote.device_id, self.other_building.pk)
        self.second.refresh_from_db()
        self.assertEqual((model_to_dict(self.second), self.second.updated_at), second_before)
        self.other_building.refresh_from_db()
        self.assertEqual(
            (model_to_dict(self.other_building), self.other_building.updated_at), remote_before
        )
        self.assertFalse(QueueOperation.objects.filter(action=QueueAction.TRANSFER).exists())
        self.assertFalse(QueueNotification.objects.filter(operation__action=QueueAction.TRANSFER).exists())

        # 同时获授权两栋楼的管理员可跨楼调队。
        response = self.multi_client.post(
            transfer_url(remote), {"target_device": self.second.pk}, follow=True
        )
        self.assertContains(response, "已调队")
        remote.refresh_from_db()
        self.assertEqual(remote.device_id, self.second.pk)
        operation = QueueOperation.objects.get(action=QueueAction.TRANSFER)
        self.assertEqual((operation.actor, operation.previous_device, operation.next_device), (
            self.multi, self.other_building, self.second,
        ))

    def test_records_that_are_not_waiting_cannot_be_transferred(self):
        entry = QueueEntry.objects.create(student=self.student, device=self.first)
        for state in QueueState:
            if state == QueueState.WAITING:
                continue
            with self.subTest(state=state):
                QueueEntry.objects.filter(pk=entry.pk).update(state=state)
                response = self.manager_client.post(
                    transfer_url(entry), {"target_device": self.second.pk}, follow=True
                )
                self.assertContains(response, "已不在等待状态")
                entry.refresh_from_db()
                self.assertEqual((entry.state, entry.device_id), (state, self.first.pk))
        self.assertFalse(QueueOperation.objects.filter(action=QueueAction.TRANSFER).exists())

    def test_transfer_rechecks_target_conditions_like_a_join(self):
        # F-30 / FR-09、SEC-REQ-13、D2、Q1、T4
        entry = self.join(self.student)
        for i in range(5):
            QueueEntry.objects.create(student=account(f"target-{i}"), device=self.second)
        room = self.other_building.room
        room.opens_at, room.closes_at = time(10), time(23)
        room.save(update_fields=["opens_at", "closes_at"])
        url = transfer_url(entry)
        local = f"不能调入 {self.second.asset_tag} · {self.second.name}："
        remote = f"不能调入 {self.other_building.asset_tag} · {self.other_building.name}："
        cases = [
            (self.manager_client, self.first, {}, "这条记录已在该设备排队。"),
            (self.manager_client, self.second, {"queue_limit": 5}, local + "队列已满，预计等待约 2 小时 30 分钟。"),
            (self.manager_client, self.second, {"state": DeviceState.MAINTENANCE}, local + "检修中，暂不能排队。"),
            (self.manager_client, self.second, {"state": DeviceState.UNKNOWN}, local + "状态不明，暂不能排队。"),
            (self.manager_client, self.second, {"is_online": False}, local + "设备已下线。"),
            (self.multi_client, self.other_building, {}, remote + "洗衣房未开放，下次开放为今天 10:00。"),
        ]
        with at(self.start):
            for client, target, changes, message in cases:
                with self.subTest(message=message):
                    Device.objects.filter(pk=target.pk).update(**changes)
                    response = client.post(url, {"target_device": target.pk}, follow=True)
                    Device.objects.filter(pk=target.pk).update(
                        queue_limit=15, state=DeviceState.IDLE, is_online=True
                    )
                    self.assertContains(response, message)
        entry.refresh_from_db()
        self.assertEqual((entry.state, entry.device_id), (QueueState.WAITING, self.first.pk))
        self.assertFalse(QueueOperation.objects.filter(action=QueueAction.TRANSFER).exists())

    def test_transfer_settles_overdue_records_on_both_devices_first(self):
        # F-31 / FR-09、FR-06、FR-12
        room = self.first.room
        room.opens_at, room.closes_at = time(6), time(23)
        room.save(update_fields=["opens_at", "closes_at"])
        target = self.other_building
        with at(self.start):
            missed = self.join(account("missed"), target)
            self.join(account("behind"), target)
            call_command("advance_queues")
            missed.refresh_from_db()
            self.assertEqual(missed.state, QueueState.CALLED)
            entry = self.join(self.student)

        # 原洗衣房已关门而定时任务漏跑：记录被停运清队，不再调队。
        with at(self.start.replace(hour=23, minute=30)):
            reason = transfer_queue(self.multi, entry.pk, target.pk)
        self.assertEqual(reason, "这条记录已不在等待状态，不能调队。")
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CANCELLED)
        self.assertEqual(entry.operations.get(action=QueueAction.ROOM_CLOSED).entry, entry)

        # 目标设备上有到期未确认的叫号：先按过号移到队尾，再排到其后。
        with at(self.start.replace(minute=20)):
            late = self.join(account("late"))
            self.assertIsNone(transfer_queue(self.multi, late.pk, target.pk))
        missed.refresh_from_db()
        behind = QueueEntry.objects.get(student__username="behind")
        late.refresh_from_db()
        self.assertEqual(missed.state, QueueState.WAITING)
        self.assertLess(behind.queued_at, missed.queued_at)
        self.assertLess(missed.queued_at, late.queued_at)
        self.assertEqual(people_ahead(late), 2)
        self.assertIn("第 3 位", QueueNotification.objects.get(operation__action=QueueAction.TRANSFER).message)

    def test_transferred_record_survives_the_next_close_sweep(self):
        # F-29 / FR-12、T2。调入的记录保留原创建时间，开门后调入的不算隔夜残留。
        room = self.other_building.room
        room.opens_at, room.closes_at = time(6), time(23)
        room.save(update_fields=["opens_at", "closes_at"])
        with at(self.start.replace(hour=22)):
            entry = self.join(self.student)
            stale = self.join(account("stale"), self.other_building)
        with at(self.start.replace(day=11, hour=8)):
            self.assertIsNone(transfer_queue(self.multi, entry.pk, self.other_building.pk))
            call_command("advance_queues")
        entry.refresh_from_db()
        stale.refresh_from_db()
        self.assertEqual((entry.state, entry.device_id), (QueueState.CALLED, self.other_building.pk))
        self.assertFalse(entry.operations.filter(action=QueueAction.ROOM_CLOSED).exists())
        self.assertEqual(stale.state, QueueState.CANCELLED)

    def test_transfer_requires_post_csrf_and_an_existing_target(self):
        # S-09 / SEC-REQ-07
        entry = self.join(self.student)
        url = transfer_url(entry)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url, {"target_device": self.second.pk}).status_code, 403)
        for value in (None, "", "not-a-device"):
            with self.subTest(value=value):
                payload = {} if value is None else {"target_device": value}
                self.assertContains(
                    self.manager_client.post(url, payload, follow=True), "请选择要调入的设备"
                )
        self.assertEqual(
            self.logistics_client.post(url, {"target_device": self.second.pk}).status_code, 403
        )
        self.assertEqual(
            self.manager_client.post(url, {"target_device": uuid4()}).status_code, 403
        )
        entry.refresh_from_db()
        self.assertEqual((entry.state, entry.device_id), (QueueState.WAITING, self.first.pk))
        self.assertFalse(QueueOperation.objects.filter(action=QueueAction.TRANSFER).exists())

        client.get(self.list_url)
        token = client.cookies["csrftoken"].value
        payload = {"target_device": str(self.second.pk), "csrfmiddlewaretoken": token}
        self.assertEqual(client.post(url, payload).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.device_id, self.second.pk)

    def test_staff_queue_page_lists_waiting_records_and_eligible_targets(self):
        with at(self.start):
            self.join(account("already-called"), self.second)
            call_command("advance_queues")
            entry = self.join(self.student)
            self.join(self.other)
        queue_url = reverse("inventory:device_queue", args=[self.first.pk])
        response = self.manager_client.get(f"{queue_url}?room={self.first.room_id}")
        self.assertContains(response, "第 1 位 · 学生 student")
        self.assertContains(response, "第 2 位 · 学生 other")
        self.assertContains(response, "预计等待约 30 分钟")
        self.assertContains(
            response, f'{self.list_url}?room={self.first.room_id}">返回洗衣设备'
        )
        self.assertContains(response, f'action="{transfer_url(entry)}?room={self.first.room_id}"')
        # 只列出可调入的设备：本机和其他楼栋的设备不在其中。
        self.assertContains(response, f'<option value="{self.second.pk}">W-A2 · 二号洗衣机')
        self.assertNotContains(response, f'<option value="{self.first.pk}"')
        self.assertNotContains(response, str(self.other_building.pk))

        response = self.manager_client.get(f"{self.list_url}?room={self.first.room_id}")
        self.assertContains(response, f'href="{queue_url}?room={self.first.room_id}">排队与调队')
        self.assertNotContains(self.client.get(self.list_url), "排队与调队")
        self.assertEqual(self.client.get(queue_url).status_code, 403)
        outside_client = Client()
        outside_client.force_login(self.outside)
        self.assertEqual(outside_client.get(queue_url).status_code, 403)

        logistics_devices = self.logistics_client.get(self.list_url)
        self.assertContains(logistics_devices, "查看排队")
        self.assertNotContains(logistics_devices, ">排队与调队<")
        logistics_queue = self.logistics_client.get(queue_url)
        self.assertEqual(logistics_queue.status_code, 200)
        self.assertContains(logistics_queue, "调队由楼栋管理员操作")
        self.assertNotContains(logistics_queue, transfer_url(entry))
        self.assertNotContains(logistics_queue, 'name="target_device"')

        Device.objects.filter(pk=self.second.pk).update(is_online=False)
        self.assertContains(self.manager_client.get(queue_url), "当前没有可调入的设备")

        # 检修保位只计入展示统计，不占目标容量：4 条等待 + 1 条 HELD、上限 5 时仍列为可调入目标。
        held_target = Device.objects.create(
            room=self.first.room, asset_tag="W-A3", name="三号洗衣机",
            state=DeviceState.IDLE, is_online=True, queue_limit=5,
        )
        for i in range(4):
            QueueEntry.objects.create(
                student=account(f"held-target-waiting-{i}"), device=held_target,
            )
        QueueEntry.objects.create(
            student=account("held-target"), device=held_target,
            state=QueueState.HELD, held_until=self.start + timedelta(hours=1),
        )
        response = self.manager_client.get(queue_url)
        self.assertContains(response, f'<option value="{held_target.pk}">W-A3 · 三号洗衣机')

    def test_queue_audit_names_only_devices_inside_the_manager_s_buildings(self):
        # S-09 / SEC-REQ-03。管理员只看本楼：调队另一端的设备不显示名称。
        entry = self.join(self.student)
        self.assertIsNone(transfer_queue(self.multi, entry.pk, self.other_building.pk))
        response = self.manager_client.get(self.audit_url(self.first))
        self.assertContains(
            response, "设备 W-A1 · 一号洗衣机（宿舍甲栋 · 一楼洗衣房） → 其他楼栋设备"
        )
        self.assertNotContains(response, "乙栋洗衣机")

        outside_client = Client()
        outside_client.force_login(self.outside)
        response = outside_client.get(self.audit_url(self.other_building))
        self.assertContains(response, "设备 其他楼栋设备 → W-B1 · 乙栋洗衣机（宿舍乙栋 · 乙栋洗衣房）")
        self.assertNotContains(response, "一号洗衣机")

        full_path = "设备 W-A1 · 一号洗衣机（宿舍甲栋 · 一楼洗衣房） → W-B1 · 乙栋洗衣机（宿舍乙栋 · 乙栋洗衣房）"
        for device in (self.first, self.other_building):
            self.assertContains(self.logistics_client.get(self.audit_url(device)), full_path)


@skipUnlessDBFeature("has_select_for_update")
class QueueTransferConcurrencyTests(TransactionTestCase):
    def race(self, operations):
        barrier = Barrier(len(operations), timeout=10)

        def execute(operation):
            try:
                barrier.wait()
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(operations)) as executor:
            return list(executor.map(execute, operations, timeout=20))

    def test_simultaneous_transfers_into_the_last_slot_admit_one(self):
        # C-03
        first, second = equipment()
        building = Building.objects.create(
            campus=first.room.building.campus, code="B", name="宿舍乙栋"
        )
        room = LaundryRoom.objects.create(
            building=building, code="B1", name="乙栋洗衣房", opens_at=None, closes_at=None
        )
        target = Device.objects.create(
            room=room, asset_tag="W-B1", name="乙栋洗衣机",
            state=DeviceState.IDLE, is_online=True, queue_limit=5,
        )
        for i in range(4):
            QueueEntry.objects.create(student=account(f"already-{i}"), device=target)
        movers = [
            QueueEntry.objects.create(student=account("mover-a"), device=first),
            QueueEntry.objects.create(student=account("mover-b"), device=second),
        ]
        origins = [mover.device_id for mover in movers]
        manager = account("multi-manager", Role.BUILDING_MANAGER)
        BuildingManagerAssignment.objects.create(user=manager, building=first.room.building)
        BuildingManagerAssignment.objects.create(user=manager, building=building)

        results = self.race([
            lambda: transfer_queue(manager, movers[0].pk, target.pk),
            lambda: transfer_queue(manager, movers[1].pk, target.pk),
        ])

        self.assertEqual(sum(result is None for result in results), 1)
        self.assertEqual(sum("队列已满" in (result or "") for result in results), 1)
        self.assertEqual(
            target.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES).count(), 5
        )
        self.assertEqual(QueueOperation.objects.filter(action=QueueAction.TRANSFER).count(), 1)
        for mover, origin, result in zip(movers, origins, results):
            mover.refresh_from_db()
            self.assertEqual(mover.state, QueueState.WAITING)
            self.assertEqual(mover.device_id, target.pk if result is None else origin)
