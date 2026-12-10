"""Process the persistent simulation queue."""

from time import sleep

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from ...simulation_jobs import process_next_simulation


class Command(BaseCommand):
    help = "Process queued simulations in a separate worker process."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process at most one job and exit")
        parser.add_argument("--poll-seconds", type=int, default=2)

    def handle(self, *args, **options):
        delay = options["poll_seconds"]
        if delay < 1:
            raise CommandError("The polling interval must be positive.")

        try:
            while True:
                close_old_connections()
                processed = process_next_simulation()
                if options["once"]:
                    self.stdout.write("Processed one job." if processed else "No queued jobs.")
                    return
                if not processed:
                    sleep(delay)
        except KeyboardInterrupt:
            self.stdout.write("Simulation worker stopped.")
        finally:
            close_old_connections()
