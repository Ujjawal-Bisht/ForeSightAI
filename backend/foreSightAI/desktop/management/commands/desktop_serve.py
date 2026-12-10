"""Serve the authenticated desktop UI on IPv4 loopback."""

from django.core.management.base import BaseCommand
from django.core.wsgi import get_wsgi_application


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--port", type=int, required=True)

    def handle(self, *args, **options):
        from waitress import serve

        serve(get_wsgi_application(), host="127.0.0.1", port=options["port"],
              max_request_body_size=130 * 1024 * 1024, threads=4)
