
import numpy as np

from foresightai.feature_extraction.embeddings import SentenceEmbeddingModel


def test_real_embedding_pipeline():
    """Verify actual model loading, single embedding, and batch embedding."""

    embedding_model = SentenceEmbeddingModel()

    texts = [
        "The software is easy to use, but startup is slow.",
        "The application has an intuitive interface and excellent performance.",
    ]

    # Test single-text embedding
    single_vector = embedding_model.embed(texts[0])

    assert single_vector.shape == (384,)
    assert np.isfinite(single_vector).all()

    # Test batch embedding
    batch_vectors = embedding_model.embed_batch(texts)

    assert batch_vectors.shape == (2, 384)
    assert np.isfinite(batch_vectors).all()

    # Normalized vectors should have an L2 norm approximately equal to 1.
    norms = np.linalg.norm(batch_vectors, axis=1)

    np.testing.assert_allclose(
        norms,
        np.ones(2),
        rtol=1e-5,
        atol=1e-5,
    )
