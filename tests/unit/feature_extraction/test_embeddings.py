
import numpy as np
import pytest

from foresightai.feature_extraction.embeddings import SentenceEmbeddingModel


class FakeEmbeddingModel:
    """Lightweight model for isolated unit testing."""

    def get_embedding_dimension(self):
        return 3

    def encode(
        self,
        texts,
        batch_size,
        show_progress_bar,
        convert_to_numpy,
        normalize_embeddings,
    ):
        return np.array(
            [[0.6, 0.8, 0.0] for _ in texts],
            dtype=np.float32,
        )


def test_embed_returns_valid_vector():
    model = SentenceEmbeddingModel(model=FakeEmbeddingModel())

    vector = model.embed("The application is easy to use.")

    assert vector.shape == (3,)
    assert vector.dtype == np.float32
    assert np.isfinite(vector).all()


def test_embed_batch_returns_correct_shape():
    model = SentenceEmbeddingModel(model=FakeEmbeddingModel())

    vectors = model.embed_batch(
        [
            "The interface is simple.",
            "The application loads slowly.",
        ]
    )

    assert vectors.shape == (2, 3)
    assert np.isfinite(vectors).all()


def test_invalid_inputs_are_rejected():
    model = SentenceEmbeddingModel(model=FakeEmbeddingModel())

    with pytest.raises(ValueError):
        model.embed("")

    with pytest.raises(TypeError):
        model.embed_batch("This is not a list.")

    with pytest.raises(ValueError):
        model.embed_batch(["Valid text", ""])
