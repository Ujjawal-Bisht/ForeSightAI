"""Load review data through the existing PostgreSQL ingestion pipeline."""

from collections import Counter
from itertools import islice
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from sqlalchemy.exc import SQLAlchemyError

from foresightai.ingestion.batch import ingest_reviews


class Command(BaseCommand):
    help = "Preprocess and load JSONL or CSV reviews into the Alembic-managed reviews table."

    def add_arguments(self, parser):
        parser.add_argument("dataset", type=Path)
        parser.add_argument("--chunk-size", type=int, default=5_000)
        parser.add_argument("--max-chunks", type=int, help="Limit the number of chunks written.")

    def handle(self, *args, **options):
        chunk_size = options["chunk_size"]
        max_chunks = options["max_chunks"]
        if chunk_size <= 0 or (max_chunks is not None and max_chunks <= 0):
            raise CommandError("Chunk size and maximum chunks must be positive.")

        from foresightai.database.connection import engine

        totals = Counter(input_records=0, inserted_records=0, duplicate_records=0, rejected_records=0)
        committed = 0
        try:
            with engine.connect() as connection:
                batches = ingest_reviews(connection, options["dataset"], chunk_size)
                try:
                    for stats in islice(batches, max_chunks):
                        connection.commit()
                        committed += 1
                        totals.update(stats)
                        if options["verbosity"] >= 2:
                            self.stdout.write(f"Committed chunk {committed}: {dict(stats)}")
                finally:
                    batches.close()
        except (OSError, ValueError, SQLAlchemyError) as exc:
            detail = type(exc).__name__ if isinstance(exc, SQLAlchemyError) else str(exc)
            raise CommandError(
                f"Load stopped after {committed} committed chunks ({dict(totals)}). {detail}"
            ) from exc

        self.stdout.write(f"Committed {committed} chunks: {dict(totals)}")
