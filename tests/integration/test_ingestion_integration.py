"""End-to-end ingestion integration test.

This test validates the reusable ingestion implementation against the real
cleaned JSONL dataset using only the first 12,000 records.

Run with:
    pytest -m integration tests/integration/test_ingestion_integration.py -v

Requirements:
    - PostgreSQL must be running.
    - Database credentials must be available through the project's .env.
"""

import json
from functools import cache
from itertools import islice
from pathlib import Path

import pytest
from langdetect import DetectorFactory

from foresightai.database.connection import engine
from foresightai.ingestion import preprocessing
from foresightai.ingestion.preprocessing import preprocess_chunk
from foresightai.ingestion.reader import read_dataset_in_chunks


PROJECT_ROOT = Path(__file__).resolve().parents[2]

CLEAN_DATASET_PATH = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "software_clean.jsonl"
)

TEST_RECORDS = 12_000
CHUNK_SIZE = 5_000
TEXT_COLUMN = "text"
RATING_COLUMN = "rating"


@pytest.fixture(scope="module")
def prepared_sample(tmp_path_factory):
    """Reuse real language detections without doing them inside database transactions."""
    if not CLEAN_DATASET_PATH.exists():
        pytest.fail(f"Clean dataset not found: {CLEAN_DATASET_PATH}")

    sample = tmp_path_factory.mktemp("software-ingestion") / "sample.jsonl"
    with CLEAN_DATASET_PATH.open(encoding="utf-8") as source:
        with sample.open("w", encoding="utf-8") as target:
            target.writelines(islice((line for line in source if line.strip()), TEST_RECORDS))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DetectorFactory, "seed", 0)
        patch.setattr(preprocessing, "detect_language", cache(preprocessing.detect_language))
        for chunk in read_dataset_in_chunks(sample, CHUNK_SIZE):
            for record in json.loads(chunk.to_json(orient="records", date_format="iso")):
                preprocessing.preprocess_record(record)
        yield sample


@pytest.mark.integration
def test_12k_ingestion_pipeline(prepared_sample):
    """Validate JSONL -> reader -> preprocessing -> PostgreSQL dedupe."""
    connection = engine.raw_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS pg_temp.review_dedupe")

        connection.commit()
    except Exception:
        connection.rollback()
        connection.close()
        raise

    total_input = 0
    total_valid = 0
    total_duplicates = 0
    total_clean = 0
    chunks_processed = 0

    try:
        # Isolate test hashes from the persistent review_dedupe table.
        with connection.cursor() as cursor:
            cursor.execute(
                """
                CREATE TEMPORARY TABLE review_dedupe (
                    review_hash VARCHAR(64) PRIMARY KEY
                ) ON COMMIT PRESERVE ROWS;
                """
            )
        connection.commit()

        for chunk in read_dataset_in_chunks(
            prepared_sample,
            chunk_size=CHUNK_SIZE,
        ):
            remaining = TEST_RECORDS - total_input
            if remaining <= 0:
                break

            if len(chunk) > remaining:
                chunk = chunk.iloc[:remaining].copy()

            clean_chunk, stats = preprocess_chunk(
                chunk=chunk,
                text_column=TEXT_COLUMN,
                rating_column=RATING_COLUMN,
                connection=connection,
            )

            connection.commit()

            chunks_processed += 1
            total_input += len(chunk)
            total_valid += stats.get("valid_before_deduplication", 0)
            total_duplicates += stats.get("duplicate_records", 0)
            total_clean += stats.get("clean_records", 0)

            assert len(clean_chunk) == stats.get(
                "clean_records", len(clean_chunk)
            )

            if total_input >= TEST_RECORDS:
                break

        assert total_input == TEST_RECORDS
        assert total_clean <= total_valid <= total_input
        assert total_duplicates + total_clean == total_valid
        assert chunks_processed > 0

        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM review_dedupe;")
            stored_hashes = cursor.fetchone()[0]

        assert stored_hashes == total_clean

    except Exception:
        connection.rollback()
        raise

    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute("DROP TABLE IF EXISTS pg_temp.review_dedupe")
            connection.commit()
        finally:
            connection.close()

@pytest.mark.integration
def test_12k_batch_insert_into_reviews(prepared_sample):
    from sqlalchemy import func, select

    from foresightai.database.models import Review
    from foresightai.ingestion.batch import ingest_reviews

    reviews = Review.__table__
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql(
                "CREATE TEMP TABLE reviews (LIKE public.reviews INCLUDING ALL) ON COMMIT DROP"
            )
            inserted = select(reviews)
            batches = list(ingest_reviews(connection, prepared_sample, CHUNK_SIZE))
            assert [batch["input_records"] for batch in batches] == [5000, 5000, 2000]
            inserted_count = sum(batch["inserted_records"] for batch in batches)
            assert inserted_count > 0
            assert connection.scalar(select(func.count()).select_from(inserted.subquery())) == inserted_count
            row = connection.execute(inserted.limit(1)).mappings().one()
            assert row["text"] == row["raw_data"]["text"]
            assert row["text_normalized"]
            assert len(row["review_hash"]) == 64
            for batch in batches:
                assert batch["input_records"] == (
                    batch["inserted_records"] + batch["duplicate_records"] + batch["rejected_records"]
                )

            replay = list(ingest_reviews(connection, prepared_sample, CHUNK_SIZE))
            assert sum(batch["inserted_records"] for batch in replay) == 0
            assert sum(batch["duplicate_records"] for batch in replay) == (
                TEST_RECORDS - sum(batch["rejected_records"] for batch in batches)
            )
            print(f"Sample input: {TEST_RECORDS}, inserted: {inserted_count}, replay inserts: 0")
        finally:
            transaction.rollback()
