"""Numerical review representation for persona clustering."""

from typing import Sequence, get_args

import numpy as np
from numpy.typing import ArrayLike, NDArray

from foresightai.feature_extraction.schema import ReviewFeatureExtraction, Sentiment

VECTOR_VERSION = "normalized-embedding-and-sentiment-v1"
SENTIMENTS = get_args(Sentiment)
SENTIMENT_WEIGHT = 0.25


def build_review_vectors(
    features: Sequence[ReviewFeatureExtraction],
    embeddings: ArrayLike,
) -> NDArray[np.float64]:
    """Concatenate unit-length embeddings with weighted sentiment indicators."""
    vectors = np.asarray(embeddings, dtype=np.float64)
    if not features or vectors.ndim != 2 or vectors.shape[0] != len(features):
        raise ValueError("Provide one embedding per review, with at least one review.")
    if not np.isfinite(vectors).all():
        raise ValueError("Embeddings must contain only finite values.")
    norms = np.linalg.norm(vectors, axis=1)
    if not np.isfinite(norms).all() or np.any(norms == 0):
        raise ValueError("Embeddings must have finite, non-zero lengths.")

    sentiment_columns = [SENTIMENTS.index(feature.overall_sentiment) for feature in features]
    sentiment = np.eye(len(SENTIMENTS))[sentiment_columns] * SENTIMENT_WEIGHT
    return np.column_stack((vectors / norms[:, None], sentiment))
