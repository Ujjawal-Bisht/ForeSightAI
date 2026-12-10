"""Verify Stage 2 resume and replay against isolated PostgreSQL tables."""

from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import func, select

from foresightai.database.connection import engine
from foresightai.database.models import Review, ReviewEmbedding, ReviewFeature
from foresightai.feature_extraction.pilot import run_feature_pilot
from foresightai.feature_extraction.schema import ReviewFeatureExtraction


@pytest.mark.integration
def test_pilot_recovers_missing_embeddings_and_skips_completed_reviews():
    extracted = ReviewFeatureExtraction(
        overall_sentiment="positive", aspects=[], pain_points=[], preferences=[],
        feature_requests=[], behavioral_signals=[],
    )
    extraction_calls = []

    def extract(text, **metadata):
        extraction_calls.append(text)
        return extracted

    def fail_embedding(texts):
        raise RuntimeError("test embedding failure")

    def embed(texts):
        return np.tile(np.eye(1, 384, dtype=np.float32), (len(texts), 1))

    extractor = SimpleNamespace(extract_review=extract)
    embedder = SimpleNamespace(dimension=384, model_name="test", embed_batch=fail_embedding)

    with engine.begin() as connection:
        for table in ("reviews", "review_features", "review_embeddings"):
            connection.exec_driver_sql(
                f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP"
            )
        connection.execute(Review.__table__.insert(), [
            dict(text_normalized=f"Synthetic review {index}", rating=5,
                 review_hash=f"{index:064x}", raw_data={})
            for index in range(3)
        ])

        @contextmanager
        def connect():
            yield connection

        @contextmanager
        def begin():
            with connection.begin_nested():
                yield connection

        test_engine = SimpleNamespace(connect=connect, begin=begin)
        with pytest.raises(RuntimeError, match="test embedding failure"):
            run_feature_pilot(test_engine, extractor, embedder, "test", 3)

        assert connection.scalar(select(func.count()).select_from(ReviewFeature.__table__)) == 3
        assert connection.scalar(select(func.count()).select_from(ReviewEmbedding.__table__)) == 0

        embedder.embed_batch = embed
        assert run_feature_pilot(test_engine, extractor, embedder, "test", 3) == {
            "cohort": 3, "features_added": 0, "embeddings_added": 3,
        }
        assert run_feature_pilot(test_engine, extractor, embedder, "test", 3) == {
            "cohort": 3, "features_added": 0, "embeddings_added": 0,
        }
        assert len(extraction_calls) == 3
