import pandas as pd
import pytest

from foresightai.ingestion import preprocessing


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, parameters):
        self.connection.queries.append(query)
        hashes = parameters[0]

        if query.lstrip().startswith("SELECT"):
            self.rows = [
                (review_hash,)
                for review_hash in hashes
                if review_hash in self.connection.existing_hashes
            ]
        else:
            self.rows = [
                (review_hash,)
                for review_hash in hashes
                if review_hash not in self.connection.existing_hashes
            ]
            self.connection.existing_hashes.update(
                review_hash for review_hash, in self.rows
            )

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, existing_hashes=()):
        self.existing_hashes = set(existing_hashes)
        self.queries = []

    def cursor(self):
        return FakeCursor(self)


def test_preprocess_chunk_batches_deduplication(monkeypatch):
    records = [
        {"review_hash": "new-hash"},
        {"review_hash": "existing-hash"},
        {"review_hash": "new-hash"},
    ]

    def fake_preprocess_record(record, **_):
        return record.copy(), None

    monkeypatch.setattr(
        preprocessing,
        "preprocess_record",
        fake_preprocess_record,
    )
    connection = FakeConnection(existing_hashes={"existing-hash"})

    clean_chunk, stats = preprocessing.preprocess_chunk(
        chunk=pd.DataFrame(records),
        text_column="text",
        rating_column="rating",
        connection=connection,
    )

    assert clean_chunk["review_hash"].tolist() == ["new-hash"]
    assert stats["input_records"] == 3
    assert stats["valid_before_deduplication"] == 3
    assert stats["duplicate_records"] == 2
    assert stats["clean_records"] == 1
    assert stats["database_errors"] == 0
    assert len(connection.queries) == 2


def test_preprocess_chunk_rejects_missing_connection():
    with pytest.raises(
        ValueError,
        match="connection is required for chunk deduplication",
    ):
        preprocessing.preprocess_chunk(
            chunk=pd.DataFrame(),
            text_column="text",
            rating_column="rating",
            connection=None,
        )


def test_preprocess_record_normalizes_content_without_changing_input(monkeypatch):
    monkeypatch.setattr(preprocessing, "detect_language", lambda text: "en")
    raw = {
        "title": " <b>Quick startup</b> ",
        "text": "<p>The software\n now starts quickly.</p>",
        "rating": "5.0",
        "asin": "test-product",
        "user_id": "test-reviewer",
    }
    original = raw.copy()
    cleaned, reason = preprocessing.preprocess_record(raw)

    assert reason is None
    assert raw == original
    assert cleaned["text_normalized"] == "The software now starts quickly."
    assert cleaned["title_normalized"] == "Quick startup"
    assert cleaned["rating"] == 5
    assert len(cleaned["review_hash"]) == 64

    equivalent, reason = preprocessing.preprocess_record({
        **raw, "text": "The software now starts quickly.", "title": "Quick startup", "rating": 5,
    })
    assert reason is None
    assert cleaned["review_hash"] == equivalent["review_hash"]


@pytest.mark.parametrize(
    ("text", "rating", "language", "expected"),
    [
        ("  ", 5, "en", "empty_or_too_short"),
        ("The software starts quickly.", True, "en", "invalid_rating"),
        ("The software starts quickly.", 4.5, "en", "invalid_rating"),
        ("The software starts quickly.", 6, "en", "invalid_rating"),
        ("Cette application fonctionne bien.", 4, "fr", "non_english"),
        ("The software starts quickly.", 4, None, "undetectable_language"),
    ],
)
def test_preprocess_record_reports_rejection_reason(monkeypatch, text, rating, language, expected):
    monkeypatch.setattr(preprocessing, "LANGUAGE_FILTER_ENABLED", True)
    monkeypatch.setattr(preprocessing, "KEEP_UNDETECTABLE_LANGUAGE", False)
    monkeypatch.setattr(preprocessing, "detect_language", lambda text: language)
    assert preprocessing.preprocess_record({"text": text, "rating": rating}) == (None, expected)
