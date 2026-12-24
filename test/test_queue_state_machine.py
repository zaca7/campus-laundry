from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management import call_command
from django.db import IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from accounts.roles import Role
from inventory.models import BuildingManagerAssignment, DeviceAction, DeviceOperation, DeviceState
from queues.models import QueueAction, QueueEntry, QueueNotification, QueueOperation, QueueState
from queues.services import advance_device_queue, join_queue

from .test_queue import account, equipment, join_url


def at(moment):
    return patch("django.utils.timezone.now", return_value=moment)


@contextmanager
def session_at(moment):
    with at(moment), patch("accounts.sessions.time", return_value=moment.timestamp()):
        yield


def confirm_url(entry):
    return reverse("queues:confirm", args=[entry.pk])


class QueueStateMachineTests(TestCase):
    start = datetime(2026, 12, 10, 9, tzinfo=ZoneInfo("Asia/Shanghai"))

    @classmethod
    def setUpTestData(cls):
        cls.first, cls.second = equipment()
        cls.student = account("student")
        cls.other = account("next-student")
        cls.manager = account("manager", Role.BUILDING_MANAGER)
        cls.outside = account("outside-manager", Role.BUILDING_MANAGER)
        cls.logistics = account("logistics", Role.LOGISTICS)
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.first.room.building)

    def setUp(self):
        self.client.force_login(self.student)
        self.manager_client = Client()
        self.manager_client.force_login(self.manager)
        self.list_url = reverse("inventory:device_list")
        self.notifications_url = reverse("queues:notifications")

    def join(self, user, device=None):
        device = device or self.first
        self.assertIsNone(join_queue(user, device.pk))
        return QueueEntry.objects.get(active_student_id=user.pk)

    def operation_url(self, action):
        return reverse("inventory:device_operation", args=[self.first.pk, action])

    def test_call_confirm_use_expiry_and_audited_auto_release(self):
        # F-12, F-14, F-15, F-26
        with at(self.start):
            self.assertEqual(self.client.post(join_url(self.first)).status_code, 302)
            entry = QueueEntry.objects.get(active_student_id=self.student.pk)
            next_entry = self.join(self.other)
            response = self.client.get(self.list_url)
            self.assertNotContains(response, confirm_url(entry))
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.WAITING)

            call_command("advance_queues")
            call_command("advance_queues")
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CALLED)
            self.assertEqual(entry.confirm_by, self.start + timedelta(minutes=10))
            self.assertEqual(entry.reserved_device_id, self.first.pk)
            response = self.client.get(self.list_url)
            self.assertContains(response, f'name="call_id" value="{entry.call_id}"')
            self.assertContains(response, "09:10:00")

        notice = QueueNotification.objects.get(operation__action=QueueAction.CALL)
        self.assertEqual(notice.operation.entry, entry)
        self.assertContains(self.client.get(self.notifications_url), "宿舍甲栋 · 一楼洗衣房")
        self.assertContains(self.client.get(self.notifications_url), "09:10:00")
        other_client = Client()
        other_client.force_login(self.other)
        self.assertNotContains(other_client.get(self.notifications_url), "已轮到你")

        confirmed_at = self.start + timedelta(minutes=1)
        with at(confirmed_at):
            self.assertContains(
                self.client.post(confirm_url(entry), {"call_id": entry.call_id}, follow=True),
                "已确认使用",
            )
        entry.refresh_from_db()
        self.first.refresh_from_db()
        self.assertEqual(entry.state, QueueState.IN_USE)
        self.assertEqual(self.first.state, DeviceState.IN_USE)
        self.assertEqual(entry.use_until, confirmed_at + timedelta(minutes=30))
        self.assertIsNone(entry.call_id)
        clear_url = self.operation_url(DeviceAction.CONFIRM_EMPTY)
        self.assertContains(
            self.manager_client.post(clear_url, follow=True), "设备当前状态不支持此操作"
        )

        with at(entry.use_until - timedelta(microseconds=1)):
            call_command("advance_queues")
        self.first.refresh_from_db()
        entry.refresh_from_db()
        self.assertEqual(self.first.state, DeviceState.IN_USE)
        self.assertEqual(entry.state, QueueState.IN_USE)
        self.assertFalse(entry.operations.filter(action=QueueAction.FINISH_USE).exists())

        with at(entry.use_until):
            call_command("advance_queues")
        self.first.refresh_from_db()
        entry.refresh_from_db()
        next_entry.refresh_from_db()
        self.assertEqual(self.first.state, DeviceState.IDLE)
        self.assertEqual(entry.state, QueueState.COMPLETED)
        self.assertIsNone(entry.active_student_id)
        self.assertIsNone(entry.reserved_device_id)
        self.assertEqual(next_entry.state, QueueState.CALLED)
        finish = entry.operations.get(action=QueueAction.FINISH_USE)
        self.assertIsNone(finish.actor_id)
        self.assertEqual(
            (finish.previous_state, finish.next_state),
            (QueueState.IN_USE, QueueState.COMPLETED),
        )
        notice = QueueNotification.objects.get(operation=finish)
        self.assertIn("请及时取走", notice.message)
        self.assertIn("设备已恢复可用", notice.message)
        notifications_page = self.client.get(self.notifications_url)
        self.assertContains(notifications_page, "使用到期")
        self.assertContains(notifications_page, "请及时取走")

        for user in (self.student, self.outside, self.logistics):
            with self.subTest(user=user.username):
                other_client.force_login(user)
                self.assertEqual(other_client.post(clear_url).status_code, 403)
        self.assertFalse(DeviceOperation.objects.filter(action=DeviceAction.CONFIRM_EMPTY).exists())
        self.assertContains(self.manager_client.post(clear_url, follow=True), "设备当前状态不支持此操作")
        self.assertFalse(DeviceOperation.objects.filter(action=DeviceAction.CONFIRM_EMPTY).exists())

        self.assertEqual(
            list(DeviceOperation.objects.filter(device=self.first).order_by("pk").values_list(
                "actor_id", "action", "previous_state", "next_state"
            )),
            [
                (self.student.pk, DeviceAction.CONFIRM_USE, DeviceState.IDLE, DeviceState.IN_USE),
                (None, DeviceAction.FINISH_USE, DeviceState.IN_USE, DeviceState.IDLE),
            ],
        )
        audit_url = reverse("inventory:device_audit", args=[self.first.pk])
        self.assertContains(self.manager_client.get(audit_url), "使用中 → 空闲")
        self.assertContains(self.manager_client.get(audit_url, {"log": "queue"}), "使用到期")
        self.assertEqual(self.client.get(audit_url).status_code, 403)
        other_client.force_login(self.outside)
        self.assertEqual(other_client.get(audit_url, {"log": "queue"}).status_code, 403)
        other_client.force_login(self.logistics)
        self.assertContains(other_client.get(audit_url), "系统 · 使用到期")

    def test_expired_confirmation_cannot_claim_a_later_call(self):
        # F-13, F-20
        with at(self.start):
            entry = self.join(self.student)
            next_entry = self.join(self.other)
            call_command("advance_queues")
        entry.refresh_from_db()
        old_id = entry.call_id
        with at(entry.confirm_by):
            response = self.client.post(confirm_url(entry), {"call_id": old_id}, follow=True)
            self.assertContains(response, "本次叫号已失效")
            self.assertFalse(DeviceOperation.objects.exists())
            call_command("advance_queues")
            entry.refresh_from_db()
            next_entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.WAITING)
            self.assertGreater(entry.queued_at, next_entry.queued_at)
            self.assertEqual(next_entry.state, QueueState.CALLED)
            next_call = next_entry.call_id
            self.assertContains(
                self.client.post(confirm_url(entry), {"call_id": old_id}, follow=True),
                "本次叫号已失效",
            )
            next_entry.refresh_from_db()
            self.assertEqual(next_entry.call_id, next_call)
            self.assertEqual(self.first.queue_entries.filter(state__in=QueueEntry.QUEUED_STATES).count(), 2)

        with at(next_entry.confirm_by):
            call_command("advance_queues")
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CALLED)
            self.assertNotEqual(entry.call_id, old_id)
            self.assertContains(
                self.client.post(confirm_url(entry), {"call_id": old_id}, follow=True),
                "本次叫号已失效",
            )
            self.assertFalse(DeviceOperation.objects.exists())
            self.assertContains(
                self.client.post(confirm_url(entry), {"call_id": entry.call_id}, follow=True),
                "已确认使用",
            )

    def assert_call_survives_session_end(self, *, logout):
        # F-02、F-12、F-13：登录期限和叫号期限独立计时。
        with session_at(self.start):
            self.client.force_login(self.student)
            cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        called_at = self.start + timedelta(hours=1, minutes=55)
        with session_at(called_at):
            entry = self.join(self.student)
            advance_device_queue(self.first.pk)
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CALLED)
            call_id, deadline = entry.call_id, entry.confirm_by
            if logout:
                self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)
                self.client.cookies[settings.SESSION_COOKIE_NAME] = cookie

        retry_at = called_at + timedelta(minutes=1) if logout else self.start + timedelta(hours=2)
        with session_at(retry_at):
            url = confirm_url(entry)
            response = self.client.post(url, {"call_id": call_id})
            self.assertRedirects(response, f"/login/?next={url}", fetch_redirect_response=False)
            self.client.force_login(self.student)
            self.assertContains(self.client.get(self.list_url), f'name="call_id" value="{call_id}"')
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CALLED)
            self.assertEqual(entry.active_student_id, self.student.pk)
            self.assertEqual(entry.reserved_device_id, self.first.pk)
            self.assertEqual(entry.confirm_by, deadline)
        return entry

    def test_session_timeout_allows_relogin_and_confirmation_before_original_deadline(self):
        entry = self.assert_call_survives_session_end(logout=False)
        with session_at(entry.confirm_by - timedelta(seconds=1)):
            self.client.post(confirm_url(entry), {"call_id": entry.call_id})
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.IN_USE)

    def test_logout_invalidates_old_cookie_and_relogin_does_not_extend_call(self):
        entry = self.assert_call_survives_session_end(logout=True)
        with session_at(entry.confirm_by):
            response = self.client.post(confirm_url(entry), {"call_id": entry.call_id}, follow=True)
            self.assertContains(response, "本次叫号已失效")
            self.assertFalse(entry.operations.filter(action=QueueAction.CONFIRM).exists())
            advance_device_queue(self.first.pk)
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.EXPIRED)
        self.assertIsNone(entry.active_student_id)
        self.assertIsNone(entry.reserved_device_id)

    def test_lone_no_show_releases_personal_slot(self):
        with at(self.start):
            entry = self.join(self.student)
            call_command("advance_queues")
        entry.refresh_from_db()
        with at(entry.confirm_by):
            call_command("advance_queues")
            call_command("advance_queues")
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.EXPIRED)
            self.assertIsNone(entry.active_student_id)
            self.assertIsNone(entry.reserved_device_id)
            self.assertEqual(entry.operations.filter(action=QueueAction.CALL).count(), 1)
            new_entry = self.join(self.student)
            self.assertNotEqual(new_entry.pk, entry.pk)

    def test_maintenance_terminates_use_and_expires_held_queue_once(self):
        # F-16, F-17
        with at(self.start):
            entry = self.join(self.student)
            waiting = self.join(self.other)
            call_command("advance_queues")
            entry.refresh_from_db()
            self.client.post(confirm_url(entry), {"call_id": entry.call_id})

        timing_url = reverse("inventory:queue_timing", args=[self.first.pk])
        values = {
            "confirm_seconds": 300, "expected_usage_seconds": 900,
            "maintenance_seconds": 7200, "queue_limit": 5,
        }
        with at(self.start + timedelta(minutes=1)):
            self.assertEqual(self.manager_client.post(timing_url, values).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.use_until, self.start + timedelta(minutes=30))
        report_url = self.operation_url(DeviceAction.REPORT_FAULT)
        report_at = self.start.replace(hour=20)
        with at(report_at):
            self.manager_client.post(report_url)
        entry.refresh_from_db()
        waiting.refresh_from_db()
        self.assertEqual(entry.state, QueueState.FAULT_TERMINATED)
        self.assertIsNone(entry.active_student_id)
        self.assertEqual(waiting.state, QueueState.HELD)
        self.assertEqual(waiting.held_until, report_at + timedelta(hours=2))
        hold_until = waiting.held_until
        self.assertEqual(
            QueueNotification.objects.filter(
                operation__action__in=(QueueAction.FAULT_TERMINATE, QueueAction.HOLD)
            ).count(), 2
        )
        self.assertContains(self.client.get(self.notifications_url), "本次使用因故障终止")

        # 检修保位也计入排队统计并在排队与调队页展示，但不能调队。
        self.assertContains(self.manager_client.get(self.list_url), "1 / 5 人")
        queue_page = self.manager_client.get(reverse("inventory:device_queue", args=[self.first.pk]))
        self.assertContains(queue_page, "检修保位")
        self.assertContains(queue_page, "检修保位至")
        self.assertContains(queue_page, self.other.get_username())
        self.assertNotContains(queue_page, 'name="target_device"')
        other_client = Client()
        other_client.force_login(self.other)
        self.assertContains(other_client.get(self.list_url), "第 1 位")

        room = self.first.room
        room.opens_at, room.closes_at = time(6), time(23)
        room.save(update_fields=["opens_at", "closes_at"])
        with at(hold_until - timedelta(microseconds=1)):
            self.manager_client.post(report_url)
            call_command("advance_queues")
            waiting.refresh_from_db()
            self.assertEqual(waiting.held_until, hold_until)
            self.assertEqual(waiting.state, QueueState.HELD)
        with at(hold_until):
            call_command("advance_queues")
            call_command("advance_queues")
        waiting.refresh_from_db()
        self.assertEqual(waiting.state, QueueState.CANCELLED)
        self.assertIsNone(waiting.active_student_id)
        self.assertEqual(DeviceOperation.objects.filter(action=DeviceAction.REPORT_FAULT).count(), 1)
        expired = QueueNotification.objects.get(operation__action=QueueAction.HOLD_EXPIRED)
        self.assertEqual(expired.operation.entry, waiting)
        self.assertIsNone(expired.operation.actor_id)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(self.notifications_url), "检修保位已到期")

    def test_restore_keeps_remaining_confirmation_and_invalidates_original_form(self):
        # F-18
        with at(self.start):
            entry = self.join(self.student)
            waiting = self.join(self.other)
            call_command("advance_queues")
        entry.refresh_from_db()
        stale_id = entry.call_id
        with at(self.start + timedelta(minutes=4)):
            self.manager_client.post(self.operation_url(DeviceAction.REPORT_FAULT))
        entry.refresh_from_db()
        waiting.refresh_from_db()
        self.assertEqual(entry.state, QueueState.HELD)
        self.assertEqual(waiting.state, QueueState.HELD)
        self.assertEqual(entry.remaining_confirmation, timedelta(minutes=6))
        self.assertIsNone(waiting.remaining_confirmation)
        self.assertIsNone(entry.call_id)
        self.assertEqual(QueueNotification.objects.filter(operation__action=QueueAction.HOLD).count(), 2)
        previous_deadline = entry.held_until
        with at(self.start + timedelta(minutes=5)):
            response = self.manager_client.post(
                reverse("inventory:queue_timing", args=[self.first.pk]),
                {"confirm_seconds": 300, "expected_usage_seconds": 900,
                 "maintenance_seconds": 7200, "queue_limit": 5},
            )
            self.assertEqual(response.status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.held_until, previous_deadline)
        self.assertEqual(entry.remaining_confirmation, timedelta(minutes=6))
        restored = self.start + timedelta(hours=4)
        with at(restored):
            self.manager_client.post(self.operation_url(DeviceAction.RESTORE))
            entry.refresh_from_db()
            waiting.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CALLED)
            self.assertEqual(entry.confirm_by, restored + timedelta(minutes=6))
            self.assertEqual(waiting.state, QueueState.WAITING)
            self.assertNotEqual(entry.call_id, stale_id)
            self.assertContains(
                self.client.post(confirm_url(entry), {"call_id": stale_id}, follow=True),
                "本次叫号已失效",
            )
            self.assertTrue(QueueOperation.objects.filter(
                entry=entry, action=QueueAction.RESUME, actor=self.manager,
                previous_state=QueueState.HELD, next_state=QueueState.WAITING,
            ).exists())

    def test_online_verification_preserves_live_use_right(self):
        with at(self.start):
            entry = self.join(self.student)
            self.join(self.other)
            call_command("advance_queues")
            entry.refresh_from_db()
            self.client.post(confirm_url(entry), {"call_id": entry.call_id})
            entry.refresh_from_db()
            self.manager_client.post(self.operation_url(DeviceAction.TAKE_OFFLINE))
            self.manager_client.post(self.operation_url(DeviceAction.BRING_ONLINE))
            verify_url = self.operation_url(DeviceAction.VERIFY)
            self.assertContains(
                self.manager_client.post(verify_url, follow=True), "设备当前状态不支持此操作"
            )
            self.first.refresh_from_db()
            self.assertEqual(self.first.state, DeviceState.UNKNOWN)
            self.assertEqual(QueueEntry.objects.get(reserved_device_id=self.first.pk), entry)
        with at(entry.use_until):
            self.manager_client.post(verify_url)
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.COMPLETED)
        self.assertEqual(QueueEntry.objects.get(reserved_device_id=self.first.pk).student, self.other)

    def test_no_call_outside_or_short_of_window_and_supports_overnight(self):
        room = self.first.room
        room.opens_at, room.closes_at = time(22), time(6)
        room.save(update_fields=["opens_at", "closes_at"])
        with at(self.start.replace(hour=23, minute=59)):
            entry = self.join(self.student)
        next_day = self.start + timedelta(days=1)
        with at(next_day.replace(hour=5, minute=51)):
            call_command("advance_queues")
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.WAITING)
        with at(next_day.replace(hour=6)):
            call_command("advance_queues")
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CANCELLED)
        with at(next_day.replace(hour=22)):
            entry = self.join(self.student)
        following_day = next_day + timedelta(days=1)
        with at(following_day.replace(hour=5, minute=50)):
            call_command("advance_queues")
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CALLED)
        self.assertEqual(entry.confirm_by, following_day.replace(hour=6))

    def test_confirm_requires_post_csrf_and_an_owned_current_call(self):
        with at(self.start):
            entry = self.join(self.student)
            call_command("advance_queues")
        entry.refresh_from_db()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        url = confirm_url(entry)
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url, {"call_id": entry.call_id}).status_code, 403)
        with at(self.start):
            self.client.force_login(self.other)
            self.assertEqual(self.client.post(url, {"call_id": entry.call_id}).status_code, 404)
            self.client.force_login(self.student)
            self.assertContains(self.client.post(url, follow=True), "本次叫号已失效")
        self.assertFalse(DeviceOperation.objects.exists())
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CALLED)

    def test_database_rejects_second_reservation_for_same_device(self):
        entry = QueueEntry.objects.create(student=self.student, device=self.first, state=QueueState.IN_USE)
        with self.assertRaises(IntegrityError), transaction.atomic():
            QueueEntry.objects.create(student=self.other, device=self.first, state=QueueState.CALLED)
        entry.refresh_from_db()
        self.assertEqual(entry.reserved_device_id, self.first.pk)

    def test_manager_timing_changes_apply_to_future_calls(self):
        settings_url = reverse("inventory:queue_timing", args=[self.first.pk])
        values = {
            "confirm_seconds": 300,
            "expected_usage_seconds": 900,
            "maintenance_seconds": 7200,
            "queue_limit": 20,
        }
        with at(self.start):
            entry = self.join(self.student)
            next_entry = self.join(self.other)
            call_command("advance_queues")
        entry.refresh_from_db()
        other_client = Client()
        for user in (self.student, self.outside, self.logistics):
            with self.subTest(user=user.username):
                other_client.force_login(user)
                self.assertEqual(other_client.post(settings_url, values).status_code, 403)
        self.manager_client.post(settings_url, {**values, "confirm_seconds": 0})
        self.first.refresh_from_db()
        self.assertEqual(self.first.confirm_seconds, 600)
        self.assertContains(self.manager_client.post(settings_url, values, follow=True), "已保存排队时限")
        operation = DeviceOperation.objects.get(action=DeviceAction.QUEUE_TIMING)
        self.assertEqual(operation.actor, self.manager)
        self.assertEqual(operation.previous_timing["confirm_seconds"], 600)
        self.assertEqual(operation.next_timing, values)
        entry.refresh_from_db()
        self.assertEqual(entry.confirm_by, self.start + timedelta(minutes=10))
        with at(entry.confirm_by):
            call_command("advance_queues")
        next_entry.refresh_from_db()
        self.assertEqual(next_entry.confirm_by, entry.confirm_by + timedelta(minutes=5))


@skipUnlessDBFeature("has_select_for_update")
class QueueReservationConcurrencyTests(TransactionTestCase):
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

    def test_simultaneous_workers_and_confirm_requests_make_one_reservation(self):
        # C-02
        first, _ = equipment()
        student = account("first")
        self.assertIsNone(join_queue(student, first.pk))
        self.assertIsNone(join_queue(account("second"), first.pk))
        self.race([lambda: advance_device_queue(first.pk)] * 2)
        called = QueueEntry.objects.get(device=first, state=QueueState.CALLED)
        self.assertEqual(called.student, student)
        self.assertEqual(QueueNotification.objects.filter(operation__action=QueueAction.CALL).count(), 1)

        clients = [Client(), Client()]
        for client in clients:
            client.force_login(student)

        def confirm(client):
            response = client.post(confirm_url(called), {"call_id": called.call_id}, follow=True)
            self.assertEqual(response.status_code, 200)
            return "已确认使用" in response.content.decode()

        self.assertCountEqual(self.race([lambda client=client: confirm(client) for client in clients]), [True, False])
        self.assertEqual(QueueEntry.objects.filter(device=first, state=QueueState.IN_USE).count(), 1)
        self.assertEqual(QueueEntry.objects.filter(device=first, state=QueueState.WAITING).count(), 1)
        self.assertEqual(DeviceOperation.objects.filter(action=DeviceAction.CONFIRM_USE).count(), 1)
