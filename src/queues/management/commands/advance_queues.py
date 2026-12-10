from django.core.management.base import BaseCommand

from queues.models import QueueEntry
from queues.services import advance_device_queue


class Command(BaseCommand):
    help = "推进设备叫号、过号、使用到期和检修保位到期。"

    def handle(self, *args, **options):
        device_ids = list(
            QueueEntry.objects.filter(state__in=QueueEntry.ACTIVE_STATES)
            .values_list("device_id", flat=True)
            .distinct()
        )
        for device_id in device_ids:
            advance_device_queue(device_id)
