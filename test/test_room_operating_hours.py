from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from accounts.roles import Role
from inventory.models import (
    Building,
    BuildingManagerAssignment,
    Device,
    DeviceState,
    LaundryRoom,
    RoomHoursChange,
)
from inventory.services import update_room_hours
from queues.models import QueueAction, QueueEntry, QueueNotification, QueueState
from queues.services import confirm_queue, join_queue

from .test_queue import account, equipment
from .test_queue_state_machine import at


DEFAULT_HOURS = {"opens_at": "06:00", "closes_at": "23:00"}
OVERNIGHT_HOURS = {"opens_at": "22:00", "closes_at": "06:00"}
START = datetime(2026, 12, 10, 9, tzinfo=ZoneInfo("Asia/Shanghai"))


class RoomOperatingHoursTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first, cls.second = equipment()
        cls.room = cls.first.room
        cls.empty_room = LaundryRoom.objects.create(
            building=cls.room.building, code="A2", name="本楼无设备洗衣房"
        )
        other_building = Building.objects.create(
            campus=cls.room.building.campus, code="B", name="宿舍乙栋"
        )
        cls.other_room = LaundryRoom.objects.create(
            building=other_building, code="B1", name="外楼洗衣房"
        )
        cls.student = account("student")
        cls.other = account("other")
        cls.manager = account("assigned-manager", Role.BUILDING_MANAGER)
        cls.logistics = account("logistics", Role.LOGISTICS)
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.room.building)

    def set_hours(self, data=DEFAULT_HOURS):
        _, form = update_room_hours(self.logistics, self.room.pk, data)
        self.assertTrue(form.is_valid(), form.errors)

    def join(self, student, device=None):
        device = device or self.first
        self.assertIsNone(join_queue(student, device.pk))
        return QueueEntry.objects.get(active_student_id=student.pk)

    def test_hours_configuration_is_logistics_only_and_requires_csrf(self):
        rooms_url = reverse("inventory:room_hours_list")
        own_url = reverse("inventory:room_hours", args=[self.room.pk])
        other_url = reverse("inventory:room_hours", args=[self.other_room.pk])
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(rooms_url).status_code, 403)
        self.assertEqual(self.client.post(own_url, OVERNIGHT_HOURS).status_code, 403)

        self.client.force_login(self.manager)
        self.assertNotContains(self.client.get(reverse("inventory:device_list")), rooms_url)
        self.assertEqual(self.client.get(rooms_url).status_code, 403)
        self.assertEqual(self.client.get(own_url).status_code, 403)
        self.assertEqual(self.client.get(other_url).status_code, 403)
        self.assertEqual(self.client.post(own_url, OVERNIGHT_HOURS).status_code, 403)
        self.assertEqual(self.client.post(other_url, OVERNIGHT_HOURS).status_code, 403)
        self.room.refresh_from_db()
        self.other_room.refresh_from_db()
        self.assertEqual((self.room.opens_at, self.room.closes_at), (None, None))
        self.assertEqual((self.other_room.opens_at, self.other_room.closes_at), (time(6), time(23)))
        self.assertFalse(RoomHoursChange.objects.exists())

        self.client.force_login(self.logistics)
        self.assertContains(self.client.get(reverse("inventory:device_list")), rooms_url)
        rooms = self.client.get(rooms_url)
        self.assertContains(rooms, self.room.name)
        self.assertContains(rooms, self.empty_room.name)
        self.assertContains(rooms, "06:00–23:00")
        self.assertContains(rooms, self.other_room.name)
        self.assertEqual(self.client.get(own_url).status_code, 200)

        logistics_client = Client(enforce_csrf_checks=True)
        logistics_client.force_login(self.logistics)
        self.assertEqual(logistics_client.get(own_url).status_code, 200)
        self.assertEqual(logistics_client.post(own_url, OVERNIGHT_HOURS).status_code, 403)
        payload = {**OVERNIGHT_HOURS, "csrfmiddlewaretoken": logistics_client.cookies["csrftoken"].value}
        with at(START):
            self.assertContains(logistics_client.post(own_url, payload, follow=True), "已保存营业时段")
            self.assertEqual(logistics_client.post(own_url, payload).status_code, 302)
        change = RoomHoursChange.objects.get(room=self.room)
        self.assertEqual((change.actor, change.changed_at), (self.logistics, START))
        self.assertEqual((change.previous_opens_at, change.previous_closes_at), (None, None))
        self.assertEqual((change.opens_at, change.closes_at), (time(22), time(6)))
        self.assertContains(logistics_client.get(rooms_url), "22:00–06:00（次日关门）")

        self.assertContains(self.client.post(other_url, {"all_day": "on"}, follow=True), "已保存营业时段")
        self.other_room.refresh_from_db()
        self.assertEqual((self.other_room.opens_at, self.other_room.closes_at), (None, None))

    def test_invalid_hours_leave_existing_schedule_unchanged(self):
        self.client.force_login(self.logistics)
        url = reverse("inventory:room_hours", args=[self.other_room.pk])
        for payload in (
            {"opens_at": "06:00"},
            {"opens_at": "06:00", "closes_at": "06:00"},
            {"opens_at": "25:00", "closes_at": "23:00"},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(url, payload)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
        self.other_room.refresh_from_db()
        self.assertEqual((self.other_room.opens_at, self.other_room.closes_at), (time(6), time(23)))
        self.assertIsNone(self.other_room.hours_changed_at)
        self.assertFalse(RoomHoursChange.objects.exists())

    def test_tail_window_uses_configured_confirmation_length(self):
        # F-21
        with at(START):
            self.set_hours()
        with at(START.replace(hour=22, minute=49)):
            first = self.join(self.student)
            call_command("advance_queues")
        first.refresh_from_db()
        self.assertEqual(first.state, QueueState.CALLED)
        self.assertEqual(first.confirm_by, START.replace(hour=22, minute=59))

        with at(START.replace(hour=22, minute=51)):
            second = self.join(self.other, self.second)
            call_command("advance_queues")
        second.refresh_from_db()
        self.assertEqual(second.state, QueueState.WAITING)
        self.assertFalse(second.operations.filter(action=QueueAction.CALL).exists())

        Device.objects.filter(pk=self.second.pk).update(confirm_seconds=7 * 60)
        with at(START.replace(hour=22, minute=53)):
            call_command("advance_queues")
        second.refresh_from_db()
        self.assertEqual(second.state, QueueState.CALLED)
        self.assertEqual(second.confirm_by, START.replace(hour=23))

    def test_exact_close_blocks_scheduled_room_and_all_day_still_accepts(self):
        # F-24
        self.other_room.opens_at = self.other_room.closes_at = None
        self.other_room.save(update_fields=["opens_at", "closes_at"])
        all_day = Device.objects.create(
            room=self.other_room, name="全天设备", asset_tag="24H", state=DeviceState.IDLE, is_online=True
        )
        with at(START):
            self.set_hours()
        with at(START.replace(hour=23)):
            self.assertIn("明天 06:00", join_queue(self.student, self.first.pk))
            entry = self.join(self.student, all_day)
            call_command("advance_queues")
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CALLED)
        self.assertFalse(QueueEntry.objects.filter(device=self.first).exists())

    def test_use_end_after_close_completes_automatically_and_next_day_resumes(self):
        # F-14, F-15, F-22, F-23
        waiter = account("waiter")
        with at(START):
            self.set_hours()
        with at(START.replace(hour=22, minute=50)):
            using = self.join(self.student)
            call_command("advance_queues")
            using.refresh_from_db()
            self.assertTrue(confirm_queue(self.student, using.pk, using.call_id))
        with at(START.replace(hour=22, minute=51)):
            waiting = self.join(waiter)
            call_command("advance_queues")

        with at(START.replace(hour=23)):
            call_command("advance_queues")
        self.first.refresh_from_db()
        using.refresh_from_db()
        waiting.refresh_from_db()
        self.assertEqual(waiting.state, QueueState.CANCELLED)
        self.assertIsNone(waiting.active_student_id)
        self.assertEqual(using.state, QueueState.IN_USE)
        self.assertEqual(self.first.state, DeviceState.IN_USE)
        self.assertEqual(
            QueueNotification.objects.get(operation__action=QueueAction.ROOM_CLOSED).operation.entry,
            waiting,
        )

        with at(START.replace(hour=23, minute=20)):
            call_command("advance_queues")
        self.first.refresh_from_db()
        using.refresh_from_db()
        self.assertEqual(self.first.state, DeviceState.IDLE)
        self.assertEqual(using.state, QueueState.COMPLETED)
        self.assertIsNone(using.active_student_id)
        finish = using.operations.get(action=QueueAction.FINISH_USE)
        self.assertIn("请及时取走", QueueNotification.objects.get(operation=finish).message)

        with at((START + timedelta(days=1)).replace(hour=6)):
            next_waiting = self.join(waiter)
            call_command("advance_queues")
        next_waiting.refresh_from_db()
        self.assertEqual(next_waiting.state, QueueState.CALLED)

    def test_schedule_change_can_close_immediately_and_notify_pending_users(self):
        another_student = account("another-device-student")
        with at(START):
            called = self.join(self.student)
            waiting = self.join(self.other)
            other_called = self.join(another_student, self.second)
            call_command("advance_queues")
            called.refresh_from_db()
            waiting.refresh_from_db()
            other_called.refresh_from_db()
            self.assertEqual(called.state, QueueState.CALLED)
            self.assertEqual(waiting.state, QueueState.WAITING)
            self.assertEqual(other_called.state, QueueState.CALLED)
            self.set_hours({"opens_at": "06:00", "closes_at": "08:00"})
            call_command("advance_queues")

        pending = (called, waiting, other_called)
        for entry in pending:
            entry.refresh_from_db()
            self.assertEqual(entry.state, QueueState.CANCELLED)
        notices = QueueNotification.objects.filter(operation__action=QueueAction.ROOM_CLOSED)
        self.assertCountEqual(
            notices.values_list("operation__entry", flat=True), [entry.pk for entry in pending]
        )
        self.assertTrue(all("2026-12-10 09:00" in notice.message for notice in notices))

    def test_schedule_change_does_not_create_a_retroactive_close(self):
        with at((START - timedelta(days=1)).replace(hour=23, minute=30)):
            entry = self.join(self.student)
        with at(START):
            self.set_hours({"opens_at": "06:00", "closes_at": "23:55"})
            call_command("advance_queues")
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CALLED)
        self.assertFalse(entry.operations.filter(action=QueueAction.ROOM_CLOSED).exists())

    def test_earlier_closing_bounds_existing_call_even_if_worker_misses_close(self):
        with at(START):
            entry = self.join(self.student)
            call_command("advance_queues")
        entry.refresh_from_db()
        original_call_id = entry.call_id
        self.assertEqual(entry.confirm_by, START + timedelta(minutes=10))
        with at(START + timedelta(minutes=2)):
            self.set_hours({"opens_at": "09:06", "closes_at": "09:05"})
        entry.refresh_from_db()
        self.assertEqual(entry.confirm_by, START + timedelta(minutes=5))
        self.assertEqual(entry.call_id, original_call_id)
        with at(START + timedelta(minutes=7)):
            self.assertFalse(confirm_queue(self.student, entry.pk, original_call_id))
            call_command("advance_queues")
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CANCELLED)
        self.assertEqual(entry.operations.filter(action=QueueAction.ROOM_CLOSED).count(), 1)


@skipUnlessDBFeature("has_select_for_update")
class RoomHoursConcurrencyTests(TransactionTestCase):
    def test_join_and_hours_update_do_not_leave_queue_open_for_closed_room(self):
        device, _ = equipment()
        logistics = account("logistics", Role.LOGISTICS)
        student = account("student")
        barrier = Barrier(2, timeout=10)

        def concurrently(operation):
            try:
                barrier.wait()
                return operation()
            finally:
                connections.close_all()

        def change():
            _, form = update_room_hours(
                logistics, device.room_id, {"opens_at": "06:00", "closes_at": "08:00"}
            )
            return form.is_valid()

        with at(START), ThreadPoolExecutor(max_workers=2) as executor:
            save = executor.submit(concurrently, change)
            join = executor.submit(concurrently, lambda: join_queue(student, device.pk))
            self.assertTrue(save.result(timeout=20))
            reason = join.result(timeout=20)

        self.assertFalse(QueueEntry.objects.filter(active_student_id=student.pk).exists())
        device.room.refresh_from_db()
        self.assertEqual(device.room.closes_at, time(8))
        if reason is None:
            entry = QueueEntry.objects.get(student=student)
            self.assertEqual(entry.state, QueueState.CANCELLED)
            self.assertEqual(entry.operations.filter(action=QueueAction.ROOM_CLOSED).count(), 1)
        else:
            self.assertIn("明天 06:00", reason)
            self.assertFalse(QueueEntry.objects.filter(student=student).exists())
