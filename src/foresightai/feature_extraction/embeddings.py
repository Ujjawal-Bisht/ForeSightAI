
"""
Sentence embedding implementation for ForeSightAI.

Converts canonical review representations into dense numerical vectors.
The model is loaded locally and supports single-text and batch encoding.
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
from numpy.typing import NDArray

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

EmbeddingVector = NDArray[np.float32]


class SentenceEmbeddingModel:
    """Generate sentence embeddings using Sentence Transformers."""

    def __init__(
        self,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        model: Any | None = None,
    ) -> None:
        if not model_name or not model_name.strip():
            raise ValueError("model_name cannot be empty.")

        if batch_size <= 0:
            raise ValueError("batch_size must be positive.")

        self.model_name = model_name
        self.batch_size = batch_size
        self.normalize_embeddings = normalize_embeddings

        # Dependency injection allows unit tests to use a fake model.
        if model is None:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(model_name)

        self.model = model
        self.dimension = self.model.get_embedding_dimension()
        
        if not isinstance(self.dimension, int) or self.dimension <= 0:
            raise ValueError("The model must expose a valid embedding dimension.")

    def embed(self, text: str) -> EmbeddingVector:
        """Generate one embedding vector."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be a non-empty string.")

        vectors = self.embed_batch([text])
        return vectors[0]

    def embed_batch(
        self,
        texts: Sequence[str],
    ) -> EmbeddingVector:
        """Generate one embedding vector per input text."""
        if isinstance(texts, (str, bytes)):
            raise TypeError("texts must be a sequence of strings, not a string.")

        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)

        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Every input must be a non-empty string.")

        vectors = self.model.encode(
            list(texts),
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=self.normalize_embeddings,
        )

        vectors = np.asarray(vectors, dtype=np.float32)

        expected_shape = (len(texts), self.dimension)
        if vectors.shape != expected_shape:
            raise ValueError(
                f"Unexpected embedding shape {vectors.shape}; "
                f"expected {expected_shape}."
            )

        if not np.isfinite(vectors).all():
            raise ValueError("Embedding output contains non-finite values.")

        return vectors


__all__ = [
    "DEFAULT_EMBEDDING_MODEL",
    "EmbeddingVector",
    "SentenceEmbeddingModel",
]
