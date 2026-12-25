from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from accounts.roles import Role
from inventory.models import Building, Campus, Device, DeviceState, LaundryRoom
from queues.models import QueueEntry, QueueState


def account(name, role=Role.STUDENT):
    user = get_user_model().objects.create_user(username=name)
    group, _ = Group.objects.get_or_create(name=role)
    user.groups.add(group)
    return user


def equipment():
    campus = Campus.objects.create(code="MAIN", name="主校区")
    building = Building.objects.create(campus=campus, code="A", name="宿舍甲栋")
    room = LaundryRoom.objects.create(
        building=building, code="A1", name="一楼洗衣房", opens_at=None, closes_at=None
    )
    first = Device.objects.create(
        room=room, asset_tag="W-A1", name="一号洗衣机", state=DeviceState.IDLE, is_online=True
    )
    second = Device.objects.create(
        room=room, asset_tag="W-A2", name="二号洗衣机", state=DeviceState.IDLE, is_online=True
    )
    return first, second


def join_url(device):
    return reverse("queues:join", args=[device.pk])


def cancel_url(entry):
    return reverse("queues:cancel", args=[entry.pk])


class QueueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = account("student")
        cls.other = account("other")
        cls.first, cls.second = equipment()

    def setUp(self):
        self.client.force_login(self.student)
        self.list_url = reverse("inventory:device_list")

    def test_join_shows_own_rank_and_cancel_allows_joining_again(self):
        # F-06, F-11
        ahead = QueueEntry.objects.create(student=self.other, device=self.first)
        response = self.client.post(f"{join_url(self.first)}?room={self.first.room_id}", follow=True)
        self.assertContains(response, "已加入排队")
        self.assertContains(response, "第 2 位")
        self.assertContains(response, "1 人")
        self.assertContains(response, "约 30 分钟")
        self.assertNotContains(response, str(ahead.pk))
        self.assertNotContains(response, self.other.username)
        self.assertEqual(response.request["QUERY_STRING"], f"room={self.first.room_id}")

        entry = QueueEntry.objects.get(student=self.student)
        self.assertContains(response, cancel_url(entry))
        response = self.client.post(cancel_url(entry), follow=True)
        self.assertContains(response, "已取消排队")
        entry.refresh_from_db()
        self.assertEqual(entry.state, QueueState.CANCELLED)
        self.assertIsNone(entry.active_student_id)
        self.assertContains(self.client.post(cancel_url(entry), follow=True), "这条记录已结束")
        self.assertContains(self.client.post(join_url(self.second), follow=True), "第 1 位")
        self.assertEqual(QueueEntry.objects.filter(student=self.student).count(), 2)
        self.assertEqual(QueueEntry.objects.get(active_student_id=self.student.pk).device, self.second)

    def test_all_active_states_block_duplicate_and_cross_device_join(self):
        # F-07, F-08
        entry = QueueEntry.objects.create(student=self.student, device=self.first)
        for state in QueueEntry.ACTIVE_STATES:
            with self.subTest(state=state):
                QueueEntry.objects.filter(pk=entry.pk).update(state=state)
                for device in (self.first, self.second):
                    response = self.client.post(join_url(device), follow=True)
                    self.assertContains(response, "你已有一条有效排队记录")
                self.assertEqual(QueueEntry.objects.get(active_student_id=self.student.pk).pk, entry.pk)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    QueueEntry.objects.create(student=self.student, device=self.second)
        self.assertEqual(QueueEntry.objects.filter(student=self.student).count(), 1)

    def test_checks_online_state_and_appends_to_busy_device(self):
        # F-09, F-10
        for state in (DeviceState.MAINTENANCE, DeviceState.UNKNOWN):
            with self.subTest(state=state):
                Device.objects.filter(pk=self.first.pk).update(state=state)
                response = self.client.post(join_url(self.first), follow=True)
                self.assertContains(response, "暂不能排队")
                self.assertFalse(QueueEntry.objects.filter(student=self.student).exists())

        Device.objects.filter(pk=self.first.pk).update(state=DeviceState.IDLE, is_online=False)
        self.assertEqual(self.client.post(join_url(self.first)).status_code, 404)
        self.assertFalse(QueueEntry.objects.exists())
        earlier = QueueEntry.objects.create(
            student=self.other, device=self.first, queued_at=timezone.now() - timedelta(minutes=5)
        )
        Device.objects.filter(pk=self.first.pk).update(state=DeviceState.IN_USE, is_online=True)
        response = self.client.post(join_url(self.first), follow=True)
        self.assertContains(response, "第 2 位")
        entry = QueueEntry.objects.get(active_student_id=self.student.pk)
        self.assertEqual(entry.state, QueueState.WAITING)
        self.assertGreater(entry.queued_at, earlier.queued_at)
        self.client.post(cancel_url(entry))

    def test_default_capacity_accepts_fifteenth_student_and_rejects_sixteenth(self):
        # F-19 / FR-11 / SEC-REQ-13
        self.assertEqual(self.first.queue_limit, 15)
        awaiting_students = [account(f"waiting-{number}") for number in range(14)]
        QueueEntry.objects.bulk_create(
            [QueueEntry(student=student, device=self.first) for student in awaiting_students]
        )

        response = self.client.post(join_url(self.first), follow=True)
        self.assertContains(response, "已加入排队")
        self.assertContains(response, "第 15 位")
        self.assertEqual(self.first.queue_entries.count(), 15)

        self.client.force_login(self.other)
        response = self.client.post(join_url(self.first), follow=True)
        self.assertContains(response, "队列已满，预计等待约 7 小时 30 分钟")
        self.assertContains(response, "15 / 15 人")
        self.assertEqual(self.first.queue_entries.count(), 15)
        self.assertFalse(QueueEntry.objects.filter(student=self.other).exists())

    def test_capacity_and_rank_count_called_and_waiting_but_exclude_in_use(self):
        # F-19, F-20
        used = account("running")
        returned = account("returned")
        Device.objects.filter(pk=self.first.pk).update(queue_limit=5)
        for i in range(4):
            QueueEntry.objects.create(student=account(f"waiting-{i}"), device=self.first)
        occupant = QueueEntry.objects.create(student=used, device=self.first, state=QueueState.IN_USE)
        waiting = QueueEntry.objects.create(student=returned, device=self.first)
        response = self.client.post(join_url(self.first), follow=True)
        self.assertContains(response, "5 / 5 人")
        self.assertContains(response, "队列已满，预计等待约 2 小时 30 分钟")
        self.assertFalse(QueueEntry.objects.filter(student=self.student).exists())

        # 当前使用者结束后，才可对同一台设备再次叫号。
        QueueEntry.objects.filter(pk=occupant.pk).update(state=QueueState.COMPLETED)
        Device.objects.filter(pk=self.first.pk).update(queue_limit=6)
        called = QueueEntry.objects.create(student=self.other, device=self.first, state=QueueState.CALLED)
        response = self.client.post(join_url(self.first), follow=True)
        self.assertContains(response, "6 / 6 人")
        self.assertContains(response, "队列已满，预计等待约 3 小时")
        self.assertFalse(QueueEntry.objects.filter(student=self.student).exists())

        Device.objects.filter(pk=self.first.pk).update(queue_limit=7)
        self.assertContains(self.client.post(join_url(self.first), follow=True), "第 7 位")
        current = QueueEntry.objects.get(student=self.student)
        # 过号仍候排时更新时间，排序随之移到队尾。
        QueueEntry.objects.filter(pk=waiting.pk).update(queued_at=current.queued_at + timedelta(seconds=1))
        self.assertContains(self.client.get(self.list_url), "第 6 位")
        called.refresh_from_db()
        self.assertEqual(called.state, QueueState.CALLED)

        # 检修保位只计入展示统计，不占容量：4 条等待 + 1 条 HELD、上限 5 时仍显示加入排队。
        for i in range(4):
            QueueEntry.objects.create(
                student=account(f"second-waiting-{i}"), device=self.second,
            )
        QueueEntry.objects.create(
            student=account("held"), device=self.second, state=QueueState.HELD,
            held_until=timezone.now() + timedelta(hours=1),
        )
        Device.objects.filter(pk=self.second.pk).update(queue_limit=5)
        self.client.force_login(account("new-student"))
        response = self.client.get(self.list_url)
        self.assertContains(response, "5 / 5 人")
        self.assertContains(response, f'action="{reverse("queues:join", args=[self.second.pk])}"')

    def test_opening_boundaries_and_all_day_are_checked_when_posted(self):
        room = self.first.room
        room.opens_at, room.closes_at = time(6), time(23)
        room.save(update_fields=["opens_at", "closes_at"])
        shanghai = ZoneInfo("Asia/Shanghai")
        for hour, expected in ((5, "今天 06:00"), (23, "明天 06:00")):
            with self.subTest(hour=hour), patch(
                "queues.services.timezone.now", return_value=datetime(2026, 12, 7, hour, tzinfo=shanghai)
            ):
                response = self.client.post(join_url(self.first), follow=True)
                self.assertContains(response, "06:00–23:00")
                self.assertContains(response, expected)
                self.assertFalse(QueueEntry.objects.exists())

        with patch("queues.services.timezone.now", return_value=datetime(2026, 12, 7, 6, tzinfo=shanghai)):
            self.assertContains(self.client.post(join_url(self.first), follow=True), "已加入排队")
        self.client.post(cancel_url(QueueEntry.objects.get(active_student_id=self.student.pk)))

        room.opens_at, room.closes_at = time(22), time(6)
        room.save(update_fields=["opens_at", "closes_at"])
        with patch("queues.services.timezone.now", return_value=datetime(2026, 12, 7, 2, tzinfo=shanghai)):
            self.assertContains(self.client.post(join_url(self.first), follow=True), "已加入排队")
        self.client.post(cancel_url(QueueEntry.objects.get(active_student_id=self.student.pk)))

        room.opens_at = room.closes_at = None
        room.save(update_fields=["opens_at", "closes_at"])
        with patch("queues.services.timezone.now", return_value=datetime(2026, 12, 7, 23, tzinfo=shanghai)):
            response = self.client.post(join_url(self.first), follow=True)
            self.assertContains(response, "已加入排队")
            self.assertContains(response, "全天开放")

    def test_other_student_cannot_read_or_cancel_and_staff_cannot_join(self):
        # S-04
        their_entry = QueueEntry.objects.create(student=self.other, device=self.first)
        response = self.client.get(self.list_url)
        self.assertContains(response, "当前没有有效排队")
        self.assertNotContains(response, cancel_url(their_entry))
        self.assertEqual(self.client.post(cancel_url(their_entry)).status_code, 404)
        self.client.force_login(account("admin-role", Role.LOGISTICS))
        self.assertEqual(self.client.post(join_url(self.first)).status_code, 403)
        self.assertEqual(self.client.post(cancel_url(their_entry)).status_code, 403)
        their_entry.refresh_from_db()
        self.assertEqual(their_entry.state, QueueState.WAITING)
        self.assertEqual(QueueEntry.objects.count(), 1)

    def test_only_waiting_records_can_be_cancelled_and_require_post_with_csrf(self):
        entry = QueueEntry.objects.create(student=self.student, device=self.first, state=QueueState.CALLED)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        self.assertEqual(client.get(join_url(self.first)).status_code, 405)
        self.assertEqual(client.get(cancel_url(entry)).status_code, 405)
        self.assertEqual(client.post(join_url(self.first)).status_code, 403)
        self.assertEqual(client.post(cancel_url(entry)).status_code, 403)
        self.assertEqual(QueueEntry.objects.get(pk=entry.pk).state, QueueState.CALLED)
        self.assertContains(self.client.post(cancel_url(entry), follow=True), "已离开候排状态")
        self.assertEqual(QueueEntry.objects.get(pk=entry.pk).state, QueueState.CALLED)


@skipUnlessDBFeature("has_select_for_update")
class QueueConcurrencyTests(TransactionTestCase):
    def race_join(self, actors):
        clients = []
        for user, device in actors:
            client = Client()
            client.force_login(user)
            clients.append((client, join_url(device)))
        barrier = Barrier(len(clients), timeout=10)

        def post(client, url):
            try:
                barrier.wait()
                response = client.post(url, follow=True)
                return response.status_code, response.content.decode()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(clients)) as executor:
            return list(executor.map(lambda args: post(*args), clients, timeout=20))

    def test_same_student_simultaneously_targets_same_and_different_devices(self):
        # C-01
        student = account("concurrent")
        first, second = equipment()
        for target in (first, second):
            with self.subTest(target=target.asset_tag):
                results = self.race_join([(student, first), (student, target)])
                self.assertTrue(all(status == 200 for status, _ in results))
                self.assertEqual(sum("已加入排队" in body for _, body in results), 1)
                self.assertEqual(sum("你已有一条有效排队记录" in body for _, body in results), 1)
                entry = QueueEntry.objects.get(active_student_id=student.pk)
                entry.state = QueueState.CANCELLED
                entry.save(update_fields=["state", "updated_at"])

    def test_different_students_cannot_take_the_same_last_place(self):
        first, _ = equipment()
        Device.objects.filter(pk=first.pk).update(queue_limit=5)
        for i in range(4):
            QueueEntry.objects.create(student=account(f"waiting-{i}"), device=first)
        results = self.race_join([(account("concurrent-a"), first), (account("concurrent-b"), first)])
        self.assertTrue(all(status == 200 for status, _ in results))
        self.assertEqual(sum("已加入排队" in body for _, body in results), 1)
        full_notice = 'class="inventory-feedback warning" role="status">队列已满'
        self.assertEqual(sum(full_notice in body for _, body in results), 1)
        self.assertEqual(QueueEntry.objects.filter(device=first).count(), 5)
