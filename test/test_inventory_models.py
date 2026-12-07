from datetime import time

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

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


class InventoryModelsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.campus = Campus.objects.create(code="east", name="东园区")
        cls.building = cls.campus.buildings.create(code="A", name="A 楼")
        cls.room = cls.building.laundry_rooms.create(code="101", name="一层洗衣房")
        cls.device = cls.room.devices.create(asset_tag="W101", name="一号机")

    def test_hierarchy_and_defaults(self):
        device = self.device
        self.assertEqual(device.room.building.campus, self.campus)
        self.assertEqual(device.device_type, DeviceType.WASHER)
        self.assertEqual(device.state, DeviceState.UNKNOWN)
        self.assertFalse(device.is_online)
        self.assertEqual(
            (
                device.confirm_seconds,
                device.expected_usage_seconds,
                device.maintenance_seconds,
                device.queue_limit,
            ),
            (600, 1800, 21600, 15),
        )
        self.assertEqual((self.room.opens_at, self.room.closes_at), (time(6), time(23)))
        for record in (device, self.room, self.building, self.campus):
            self.assertLessEqual(record.created_at, record.updated_at)

    def test_location_codes_are_scoped_to_the_parent(self):
        other_campus = Campus.objects.create(code="west", name="西园区")
        other_building = other_campus.buildings.create(code="A", name="A 楼")
        other_building.laundry_rooms.create(code="101", name="一层洗衣房")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Building.objects.create(campus=self.campus, code="A", name="重号楼栋")
        with self.assertRaises(IntegrityError), transaction.atomic():
            LaundryRoom.objects.create(building=self.building, code="101", name="重号洗衣房")

    def test_device_asset_tag_is_unique_across_rooms(self):
        other_room = self.building.laundry_rooms.create(code="102", name="二号洗衣房")

        with self.assertRaises(IntegrityError), transaction.atomic():
            other_room.devices.create(asset_tag=self.device.asset_tag, name="同编号设备")

    def test_room_accepts_all_day_and_rejects_incomplete_hours(self):
        self.room.opens_at = None
        self.room.closes_at = None
        self.room.save(update_fields=["opens_at", "closes_at"])
        self.room.refresh_from_db()
        self.assertIsNone(self.room.opens_at)
        self.assertIsNone(self.room.closes_at)

        for hours in (
            {"opens_at": time(6), "closes_at": None},
            {"opens_at": None, "closes_at": time(23)},
            {"opens_at": time(6), "closes_at": time(6)},
        ):
            with self.subTest(hours=hours):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    LaundryRoom.objects.filter(pk=self.room.pk).update(**hours)

    def test_offline_device_keeps_its_last_state(self):
        self.device.is_online = True
        self.device.state = DeviceState.MAINTENANCE
        self.device.save(update_fields=["is_online", "state"])
        self.device.is_online = False
        self.device.save(update_fields=["is_online"])
        self.device.refresh_from_db()

        self.assertFalse(self.device.is_online)
        self.assertEqual(self.device.state, DeviceState.MAINTENANCE)

    def test_device_rejects_nonpositive_settings_and_invalid_choices(self):
        for field, value in (
            ("confirm_seconds", 0),
            ("expected_usage_seconds", 0),
            ("maintenance_seconds", 0),
            ("queue_limit", 0),
            ("state", "OFFLINE"),
            ("device_type", "OTHER"),
        ):
            with self.subTest(field=field):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Device.objects.filter(pk=self.device.pk).update(**{field: value})

    def test_building_authorizations_are_unique_per_user_and_building(self):
        manager = get_user_model().objects.create_user(username="manager")
        manager.groups.add(Group.objects.get(name=Role.BUILDING_MANAGER))
        other_building = self.campus.buildings.create(code="B", name="B 楼")

        assignment = BuildingManagerAssignment(user=manager, building=self.building)
        assignment.full_clean()
        assignment.save()
        BuildingManagerAssignment.objects.create(user=manager, building=other_building)
        self.assertEqual(manager.building_manager_assignments.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            BuildingManagerAssignment.objects.create(user=manager, building=self.building)

    def test_assignment_validation_rejects_user_without_manager_group(self):
        student = get_user_model().objects.create_user(username="student")
        student.groups.add(Group.objects.get(name=Role.STUDENT))

        with self.assertRaises(ValidationError) as error:
            BuildingManagerAssignment(user=student, building=self.building).full_clean()
        self.assertIn("user", error.exception.message_dict)

    def test_referenced_inventory_locations_are_protected(self):
        for record in (self.campus, self.building, self.room):
            with self.subTest(record=record):
                with self.assertRaises(ProtectedError):
                    record.delete()
