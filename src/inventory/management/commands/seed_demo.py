from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from inventory.demo_data import seed_demo_layout
from queues.services import join_queue


class Command(BaseCommand):
    help = "初始化本地演示用的楼栋、设备、业务账号和排队记录。"

    @transaction.atomic
    def handle(self, *args, **options):
        users, devices = seed_demo_layout("demo")
        for name in ("student", "student2"):
            student = users[name]
            if student.laundry_queue_entries.exists():
                continue
            failure = join_queue(student, devices["A"].pk)
            if failure:
                raise CommandError(f"{student.get_username()} 未能加入演示队列。{failure}")

        self.stdout.write(self.style.SUCCESS("演示数据已就绪。"))
