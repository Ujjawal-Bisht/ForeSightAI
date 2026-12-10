"""Batch ingestion into the PostgreSQL reviews table."""

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from foresightai.database.models import Review
from foresightai.ingestion.preprocessing import preprocess_record
from foresightai.ingestion.reader import read_dataset_in_chunks


def _review_timestamp(value: str | int | float | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(
            milliseconds=value
        )
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        return timestamp.replace(tzinfo=timezone.utc)
    return timestamp


def ingest_reviews(
    connection: Connection,
    path: str | Path,
    chunk_size: int = 5_000,
):
    """Yield counts per chunk. The caller owns the transaction."""
    reviews = Review.__table__
    statement = (
        insert(reviews)
        .on_conflict_do_nothing(index_elements=[reviews.c.review_hash])
        .returning(reviews.c.review_hash)
    )

    for chunk in read_dataset_in_chunks(path, chunk_size):
        rows = []
        stats = Counter(input_records=len(chunk), inserted_records=0)

        # Convert pandas missing values and timestamps to JSON-compatible values.
        for record in json.loads(chunk.to_json(orient="records", date_format="iso")):
            cleaned, reason = preprocess_record(record, text_col="text", rating_col="rating")
            if cleaned is None:
                stats[reason] += 1
                stats["rejected_records"] += 1
                continue

            rows.append({
                "rating": cleaned["rating"],
                "title": record.get("title"),
                "text": record["text"],
                "images": record.get("images"),
                "asin": record.get("asin"),
                "parent_asin": record.get("parent_asin"),
                "user_id": record.get("user_id"),
                "timestamp": _review_timestamp(record.get("timestamp")),
                "helpful_vote": record.get("helpful_vote") or 0,
                "verified_purchase": record.get("verified_purchase") or False,
                "text_normalized": cleaned["text_normalized"],
                "title_normalized": cleaned["title_normalized"],
                "review_hash": cleaned["review_hash"],
                "raw_data": record,
            })

        if rows:
            stats["inserted_records"] = len(connection.execute(statement, rows).all())
        stats["duplicate_records"] = len(rows) - stats["inserted_records"]
        yield stats
