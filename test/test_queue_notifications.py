from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from accounts.roles import Role
from inventory.models import BuildingManagerAssignment, DeviceAction, DeviceState
from inventory.services import operate_device
from queues.models import QueueAction, QueueEntry, QueueNotification, QueueNotificationReceipt, QueueOperation, QueueState
from queues.services import advance_device_queue, confirm_queue, join_queue

from .test_queue import account, equipment
from .test_queue_state_machine import at


class QueueNotificationTests(TestCase):
    start = datetime(2026, 12, 10, 9, tzinfo=ZoneInfo("Asia/Shanghai"))

    @classmethod
    def setUpTestData(cls):
        cls.device, cls.other_device = equipment()
        cls.student = account("recipient")
        cls.other = account("different-recipient")
        cls.manager = account("manager", Role.BUILDING_MANAGER)
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.device.room.building)

    def join(self, student, device=None):
        device = device or self.device
        self.assertIsNone(join_queue(student, device.pk))
        return QueueEntry.objects.get(active_student_id=student.pk)

    def configure_closing(self):
        room = self.device.room
        room.opens_at, room.closes_at = time(6), time(23)
        room.save(update_fields=["opens_at", "closes_at"])

    def test_student_reads_only_own_notice_and_unread_count_tracks_receipts(self):
        # F-25, SEC-REQ-07, SEC-REQ-12
        with at(self.start):
            self.join(self.student)
            self.join(self.other)
            call_command("advance_queues")
        with at(self.start + timedelta(minutes=1)):
            self.assertTrue(operate_device(self.manager, self.device.pk, DeviceAction.REPORT_FAULT))

        notices = QueueNotification.for_student(self.student)
        call = notices.get(operation__action=QueueAction.CALL)
        hold = notices.get(operation__action=QueueAction.HOLD)
        read_call = reverse("queues:read_notification", args=[call.pk])
        read_hold = reverse("queues:read_notification", args=[hold.pk])
        notifications_url = reverse("queues:notifications")
        self.assertEqual(self.client.get(notifications_url).status_code, 302)
        self.client.force_login(self.other)
        other_page = self.client.get(notifications_url)
        self.assertContains(other_page, "未读 1 条")
        self.assertNotContains(other_page, "已轮到你")
        self.assertNotContains(other_page, read_call)
        self.assertEqual(self.client.post(read_call).status_code, 404)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(notifications_url).status_code, 403)
        self.assertEqual(self.client.post(read_call).status_code, 403)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        page = client.get(notifications_url)
        self.assertEqual([notice.pk for notice in page.context["page"]], [hold.pk, call.pk])
        self.assertContains(page, "未读 2 条")
        self.assertContains(page, "宿舍甲栋 · 一楼洗衣房")
        self.assertContains(page, "09:10:00")
        self.assertContains(page, "排队位置保留至 2026-12-10 15:01:00")
        self.assertContains(client.get(reverse("accounts:student")), "站内通知（2 条未读）")
        device_page = client.get(reverse("inventory:device_list"))
        self.assertContains(device_page, "站内通知（2 条未读）")
        self.assertContains(device_page, "data-notification-popup")
        self.assertContains(device_page, 'data-unread-count="2"')
        self.assertContains(device_page, f'data-latest-id="{hold.pk}"')
        self.assertContains(device_page, "排队位置保留至 2026-12-10 15:01:00")
        self.assertEqual(client.get(read_call).status_code, 405)
        self.assertEqual(client.post(read_call).status_code, 403)
        self.assertFalse(QueueNotificationReceipt.objects.exists())

        payload = {"csrfmiddlewaretoken": client.cookies["csrftoken"].value, "page": 1}
        content_before = list(notices.order_by("pk").values("operation_id", "message"))
        with at(self.start + timedelta(minutes=2)):
            response = client.post(read_call, payload, follow=True)
        self.assertContains(response, "未读 1 条")
        self.assertNotContains(response, read_call)
        self.assertContains(response, "已轮到你")
        receipt = QueueNotificationReceipt.objects.get(notification=call)
        self.assertEqual(receipt.read_at, self.start + timedelta(minutes=2))
        with at(self.start + timedelta(minutes=3)):
            self.assertContains(client.post(read_call, payload, follow=True), "未读 1 条")
            self.assertContains(client.post(read_hold, payload, follow=True), "未读 0 条")
        receipt.refresh_from_db()
        self.assertEqual(receipt.read_at, self.start + timedelta(minutes=2))
        self.assertEqual(list(notices.order_by("pk").values("operation_id", "message")), content_before)
        self.assertEqual(QueueNotification.unread_count(self.other), 1)
        read_page = client.get(reverse("inventory:device_list"))
        self.assertContains(read_page, 'data-unread-count="0"')
        self.assertNotContains(read_page, f'data-latest-id="{hold.pk}"')
        self.assertNotContains(read_page, "排队位置保留至 2026-12-10 15:01:00")

    def test_closing_notifies_each_waiting_or_called_recipient_once(self):
        # F-22, F-23
        self.configure_closing()
        occupant = account("occupant")
        other_waiter = account("other-device-waiter")
        with at(self.start.replace(hour=22, minute=50)):
            called = self.join(self.student)
            waiting = self.join(self.other)
            using = self.join(occupant, self.other_device)
            waiting_on_other_device = self.join(other_waiter, self.other_device)
            call_command("advance_queues")
            using.refresh_from_db()
            self.assertTrue(confirm_queue(occupant, using.pk, using.call_id))
            called.refresh_from_db()
            self.assertEqual(called.state, QueueState.CALLED)

        with at(self.start.replace(hour=23)):
            call_command("advance_queues")
            call_command("advance_queues")
        closing_notices = QueueNotification.objects.filter(operation__action=QueueAction.ROOM_CLOSED)
        cancelled = (called, waiting, waiting_on_other_device)
        self.assertCountEqual(closing_notices.values_list("operation__entry_id", flat=True), [
            entry.pk for entry in cancelled
        ])
        for entry in cancelled:
            with self.subTest(entry=entry.pk):
                entry.refresh_from_db()
                self.assertEqual(entry.state, QueueState.CANCELLED)
                self.assertIsNone(entry.active_student_id)
                self.assertIsNone(entry.call_id)
                notice = closing_notices.get(operation__entry=entry)
                self.assertIn("一楼洗衣房", notice.message)
                self.assertIn(entry.device.asset_tag, notice.message)
                self.assertIn("2026-12-10 23:00", notice.message)
                self.assertIn("请在开放时段重新排队", notice.message)
        using.refresh_from_db()
        self.other_device.refresh_from_db()
        self.assertEqual(using.state, QueueState.IN_USE)
        self.assertEqual(self.other_device.state, DeviceState.IN_USE)
        self.assertFalse(
            QueueNotification.for_student(occupant).filter(operation__action=QueueAction.ROOM_CLOSED).exists()
        )

    def test_join_after_missed_close_clears_previous_queue_before_allocating(self):
        self.configure_closing()
        with at(self.start.replace(hour=22, minute=51)):
            old = self.join(self.student)
        reopened = (self.start + timedelta(days=1)).replace(hour=6)
        with at(reopened):
            new = self.join(self.student)
            call_command("advance_queues")
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual(old.state, QueueState.CANCELLED)
        self.assertEqual(new.state, QueueState.CALLED)
        self.assertTrue(QueueNotification.objects.filter(
            operation__entry=old, operation__action=QueueAction.ROOM_CLOSED,
        ).exists())

    def test_join_other_device_after_missed_close_releases_student_slot(self):
        # F-22：即使学生次日改排另一台设备，也要补处理原设备的停运清队。
        self.configure_closing()
        with at(self.start.replace(hour=22, minute=51)):
            old = self.join(self.student)

        reopened = (self.start + timedelta(days=1)).replace(hour=6)
        with at(reopened):
            new = self.join(self.student, self.other_device)
            call_command("advance_queues")

        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual(old.state, QueueState.CANCELLED)
        self.assertEqual(new.state, QueueState.CALLED)
        self.assertEqual(new.device, self.other_device)
        self.assertEqual(QueueNotification.for_student(self.student).filter(
            operation__entry=old, operation__action=QueueAction.ROOM_CLOSED,
        ).count(), 1)

    def test_maintenance_hold_spanning_close_resumes_at_original_rank(self):
        self.configure_closing()
        with at(self.start.replace(hour=22, minute=50)):
            first = self.join(self.student)
            second = self.join(self.other)
            call_command("advance_queues")
        with at(self.start.replace(hour=22, minute=54)):
            self.assertTrue(operate_device(self.manager, self.device.pk, DeviceAction.REPORT_FAULT))
        with at(self.start.replace(hour=23, minute=5)):
            call_command("advance_queues")
            first.refresh_from_db()
            self.assertEqual(first.state, QueueState.HELD)
            self.assertTrue(operate_device(self.manager, self.device.pk, DeviceAction.RESTORE))
            call_command("advance_queues")
            first.refresh_from_db()
            self.assertEqual(first.state, QueueState.WAITING)
        reopened = (self.start + timedelta(days=1)).replace(hour=6)
        with at(reopened):
            call_command("advance_queues")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.state, QueueState.CALLED)
        self.assertEqual(first.confirm_by, reopened + timedelta(minutes=6))
        self.assertEqual(second.state, QueueState.WAITING)
        self.assertFalse(QueueNotification.objects.filter(operation__action=QueueAction.ROOM_CLOSED).exists())

    def test_notification_and_call_roll_back_together(self):
        with at(self.start):
            entry = self.join(self.student)
            with patch(
                "queues.services.QueueNotification.objects.get_or_create",
                side_effect=RuntimeError("通知写入失败"),
            ):
                with self.assertRaises(RuntimeError):
                    advance_device_queue(self.device.pk)
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.WAITING)
            self.assertFalse(entry.operations.filter(action=QueueAction.CALL).exists())
            advance_device_queue(self.device.pk)
        self.assertEqual(QueueNotification.for_student(self.student).count(), 1)


@skipUnlessDBFeature("has_select_for_update")
class MissedCloseSwapConcurrencyTests(TransactionTestCase):
    start = datetime(2026, 12, 10, 9, tzinfo=ZoneInfo("Asia/Shanghai"))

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

    def test_opposite_cross_device_swaps_after_missed_close_admit_both(self):
        # F-22 补充：停运清队漏跑后，两名学生同时向对方所在的设备换排。
        # join_queue 此时按主键顺序持有两台设备的行锁，锁序一致则两个事务
        # 串行成功；若出现死锁，数据库会回滚其中一个事务并在结果中抛出异常。
        first, second = equipment()
        room = first.room
        room.opens_at, room.closes_at = time(6), time(23)
        room.save(update_fields=["opens_at", "closes_at"])
        student_a, student_b = account("swap-a"), account("swap-b")

        # 字段的 default 引用在建表时已捕获，不受 at() 影响，必须显式写入时刻。
        tail = self.start.replace(hour=22, minute=51)
        old_a = QueueEntry.objects.create(student=student_a, device=first, created_at=tail, queued_at=tail)
        old_b = QueueEntry.objects.create(student=student_b, device=second, created_at=tail, queued_at=tail)

        reopened = (self.start + timedelta(days=1)).replace(hour=6, minute=30)
        with at(reopened):
            results = self.race([
                lambda: join_queue(student_a, second.pk),
                lambda: join_queue(student_b, first.pk),
            ])

        self.assertEqual([None, None], results)
        for student, old, new_device in (
            (student_a, old_a, second),
            (student_b, old_b, first),
        ):
            old.refresh_from_db()
            self.assertEqual(old.state, QueueState.CANCELLED)
            self.assertTrue(QueueNotification.objects.filter(
                operation__entry=old, operation__action=QueueAction.ROOM_CLOSED,
            ).exists())
            new = QueueEntry.objects.get(active_student_id=student.pk)
            self.assertEqual(new.state, QueueState.WAITING)
            self.assertEqual(new.device_id, new_device.pk)
        self.assertEqual(QueueOperation.objects.filter(action=QueueAction.JOIN).count(), 2)
