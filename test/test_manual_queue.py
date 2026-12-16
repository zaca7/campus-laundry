from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import Role
from inventory.models import Building, BuildingManagerAssignment, LaundryRoom
from queues.models import QueueAction, QueueEntry, QueueOperation, QueueState
from queues.services import people_ahead

from .test_queue import account, equipment


class ManualQueueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.device, cls.other_device = equipment()
        cls.manager = account("queue_manager", Role.BUILDING_MANAGER)
        cls.logistics = account("queue_logistics", Role.LOGISTICS)
        cls.student = account("queue_student")
        BuildingManagerAssignment.objects.create(user=cls.manager, building=cls.device.room.building)
        cls.entry = QueueEntry.objects.create(student=cls.student, device=cls.device)
        cls.tail = QueueEntry.objects.create(
            student=account("queue_tail"), device=cls.device,
            queued_at=cls.entry.queued_at + timedelta(seconds=1),
        )
        cls.called = QueueEntry.objects.create(
            student=account("queue_called"), device=cls.device, state=QueueState.CALLED,
            confirm_by=timezone.now() + timedelta(minutes=10),
        )
        foreign_building = Building.objects.create(
            campus=cls.device.room.building.campus, code="B", name="外楼"
        )
        cls.other_device.room = LaundryRoom.objects.create(
            building=foreign_building, code="B1", name="外楼洗衣房"
        )
        cls.other_device.save(update_fields=["room"])
        cls.foreign = QueueEntry.objects.create(student=account("queue_foreign"), device=cls.other_device)
        QueueEntry.objects.create(
            student=account("queue_foreign_tail"), device=cls.other_device,
            queued_at=cls.foreign.queued_at + timedelta(seconds=1),
        )

    def move_url(self, entry, device=None):
        return reverse("inventory:device_queue_move", args=[(device or entry.device).pk, entry.pk])

    def test_assigned_manager_moves_waiting_entry_and_audits_rank(self):
        self.client.force_login(self.manager)
        queue_url = reverse("inventory:device_queue", args=[self.device.pk])
        self.assertContains(self.client.get(queue_url), self.move_url(self.entry))
        self.assertContains(self.client.post(self.move_url(self.entry), follow=True), "已移至队尾")
        self.entry.refresh_from_db()
        self.assertEqual(people_ahead(self.entry), 2)
        operation = QueueOperation.objects.get(entry=self.entry, action=QueueAction.MOVE_TO_TAIL)
        self.assertEqual((operation.actor, operation.previous_position, operation.next_position), (self.manager, 2, 3))
        self.assertEqual((operation.previous_state, operation.next_state), (QueueState.WAITING, QueueState.WAITING))
        audit_url = reverse("inventory:device_audit", args=[self.device.pk], query={"log": "queue"})
        self.assertContains(self.client.get(audit_url), "排位第 2 位 → 第 3 位")
        self.assertRedirects(self.client.post(self.move_url(self.entry)), queue_url)
        self.assertEqual(QueueOperation.objects.filter(action=QueueAction.MOVE_TO_TAIL).count(), 1)

    def test_role_scope_post_and_csrf_are_enforced(self):
        url = self.move_url(self.foreign)
        before = self.foreign.queued_at
        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.post(self.move_url(self.foreign, self.device)).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(self.move_url(self.entry)).status_code, 403)
        logistics = Client(enforce_csrf_checks=True)
        logistics.force_login(self.logistics)
        self.assertEqual(logistics.get(url).status_code, 405)
        self.assertEqual(logistics.post(url).status_code, 403)
        self.foreign.refresh_from_db()
        self.assertEqual(self.foreign.queued_at, before)
        self.assertFalse(QueueOperation.objects.filter(action=QueueAction.MOVE_TO_TAIL).exists())
        queue_url = reverse("inventory:device_queue", args=[self.other_device.pk])
        self.assertContains(logistics.get(queue_url), url)
        self.assertRedirects(logistics.post(url, {"csrfmiddlewaretoken": logistics.cookies["csrftoken"].value}), queue_url)
        self.assertTrue(QueueOperation.objects.filter(entry=self.foreign, actor=self.logistics).exists())

    def test_called_entry_keeps_its_position(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.post(self.move_url(self.called), follow=True), "无法移至队尾")
        self.called.refresh_from_db()
        self.assertEqual(self.called.state, QueueState.CALLED)
        self.assertFalse(QueueOperation.objects.filter(action=QueueAction.MOVE_TO_TAIL).exists())
