from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from ...jobs import process_next
from ...models import Job


class Command(BaseCommand):
    help = "Run the single worker managed by the desktop launcher."

    def handle(self, *args, **options):
        Job.objects.filter(status=Job.Status.PAUSING).update(status=Job.Status.PAUSED)
        Job.objects.filter(status=Job.Status.CANCELLING).update(status=Job.Status.CANCELLED, result=None)
        Job.objects.filter(status=Job.Status.RUNNING).update(
            status=Job.Status.FAILED,
            error="The application closed during analysis. Resume this job to continue.",
        )
        while True:
            close_old_connections()
            if not process_next():
                sleep(1)
