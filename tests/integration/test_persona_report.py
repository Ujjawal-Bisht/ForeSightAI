"""Exercise the persona report on isolated Stage 2 rows."""

import json
from contextlib import contextmanager
from io import StringIO
from types import SimpleNamespace

import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from backend.foreSightAI.management.commands.build_personas import Command
from foresightai.database.connection import engine
from foresightai.database.models import ReviewEmbedding, ReviewFeature
from foresightai.feature_extraction.schema import AspectSignal, ReviewFeatureExtraction
from foresightai.feature_extraction.vectors import build_review_vectors


def test_vectors_reject_zero_length_embeddings():
    feature = ReviewFeatureExtraction(
        overall_sentiment="positive", aspects=[], pain_points=[], preferences=[],
        feature_requests=[], behavioral_signals=[],
    )
    with pytest.raises(ValueError, match="non-zero"):
        build_review_vectors([feature], [[0, 0]])


@pytest.mark.integration
def test_persona_report_reads_one_version_and_preserves_representation(monkeypatch):
    features = ReviewFeature.__table__
    embeddings = ReviewEmbedding.__table__
    rng = np.random.default_rng(42)
    groups = ("performance", "usability", "reliability")
    with engine.begin() as connection:
        for table in ("review_features", "review_embeddings"):
            connection.exec_driver_sql(
                f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP"
            )

        for index in range(30):
            group = index % len(groups)
            sentiment = ("positive", "mixed", "negative")[group]
            feature = ReviewFeatureExtraction(
                overall_sentiment=sentiment,
                aspects=[AspectSignal(aspect=groups[group], sentiment=sentiment)],
                pain_points=[], preferences=[], feature_requests=[], behavioral_signals=[],
            )
            feature_id = connection.scalar(features.insert().values(
                review_id=index + 1, extraction_version="test-version",
                extracted_features=feature.model_dump(mode="json"), canonical_text="Synthetic",
            ).returning(features.c.id))
            vector = rng.normal(0, 0.005, 384)
            vector[group] = 1
            connection.execute(embeddings.insert().values(
                feature_id=feature_id, embedding_model="test-model", embedding=vector,
            ))
        connection.execute(features.insert().values(
            review_id=31, extraction_version="other-version",
            extracted_features=feature.model_dump(mode="json"), canonical_text="Other version",
        ).returning(features.c.id))
        other_feature = connection.scalar(features.select().with_only_columns(features.c.id).where(
            features.c.review_id == 31
        ))
        connection.execute(embeddings.insert().values(
            feature_id=other_feature, embedding_model="test-model", embedding=vector,
        ))

        @contextmanager
        def connect():
            yield connection

        monkeypatch.setattr("foresightai.database.connection.engine", SimpleNamespace(connect=connect))
        options = dict(extraction_version="test-version", embedding_model="test-model", limit=40, seed=42)
        first, second = StringIO(), StringIO()
        with threadpool_limits(limits=1):
            Command(stdout=first).handle(**options)
            Command(stdout=second).handle(**options)

    assert first.getvalue() == second.getvalue()
    report = json.loads(first.getvalue())
    assert report["review_ids"] == list(range(1, 31))
    assert [run["k"] for run in report["runs"]] == list(range(3, 16))
    assert report["skipped_k"] == []
    for run in report["runs"]:
        assert sum(persona["review_count"] for persona in run["personas"]) == 30
        assert len(run["assignments"]) == 30
        for persona in run["personas"]:
            assert all(
                run["assignments"][review_id - 1] == persona["cluster"]
                for review_id in persona["representative_review_ids"]
            )
    three_clusters = report["runs"][0]
    assert {persona["top_aspects"][0][0] for persona in three_clusters["personas"]} == set(groups)
