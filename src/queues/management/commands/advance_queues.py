from django.core.management.base import BaseCommand

from queues.models import QueueEntry
from queues.services import advance_device_queue


class Command(BaseCommand):
    help = "推进设备叫号，处理过号、使用到期、检修保位到期和停运清队。"

    def handle(self, *args, **options):
        device_ids = list(
            QueueEntry.objects.filter(state__in=QueueEntry.ACTIVE_STATES)
            .values_list("device_id", flat=True)
            .distinct()
        )
        for device_id in device_ids:
            advance_device_queue(device_id)
