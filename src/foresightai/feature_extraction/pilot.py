"""Persist a bounded cohort of extracted review features and embeddings."""

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from foresightai.database.models import Review, ReviewEmbedding, ReviewFeature
from foresightai.feature_extraction.embeddings import SentenceEmbeddingModel
from foresightai.feature_extraction.llm_extractor import LLMExtractor
from foresightai.feature_extraction.representation import build_representation_text


def run_feature_pilot(
    engine: Engine,
    extractor: LLMExtractor,
    embedder: SentenceEmbeddingModel,
    extraction_version: str,
    limit: int,
) -> dict[str, int]:
    """Process a stable cohort, reusing previously committed intermediate results."""
    reviews = Review.__table__
    features = ReviewFeature.__table__
    embeddings = ReviewEmbedding.__table__
    if limit <= 0:
        raise ValueError("The review limit must be positive.")
    if embedder.dimension != embeddings.c.embedding.type.dim:
        raise ValueError("The embedding dimension does not match the database schema.")

    with engine.connect() as connection:
        cohort = connection.execute(
            select(reviews.c.id, reviews.c.text_normalized, reviews.c.title_normalized, reviews.c.rating)
            .where(func.length(func.btrim(reviews.c.text_normalized)) > 0)
            .order_by(reviews.c.id)
            .limit(limit)
        ).all()
        cohort_ids = [review.id for review in cohort]
        existing = set(connection.scalars(
            select(features.c.review_id).where(
                features.c.review_id.in_(cohort_ids),
                features.c.extraction_version == extraction_version,
            )
        ))

    feature_count = 0
    for review in cohort:
        if review.id in existing:
            continue
        extracted = extractor.extract_review(
            review.text_normalized, title=review.title_normalized, rating=review.rating
        )
        with engine.begin() as connection:
            result = connection.execute(
                insert(features).values(
                    review_id=review.id,
                    extraction_version=extraction_version,
                    extracted_features=extracted.model_dump(mode="json"),
                    canonical_text=build_representation_text(extracted),
                ).on_conflict_do_nothing(
                    index_elements=[features.c.review_id, features.c.extraction_version]
                ).returning(features.c.id)
            )
            feature_count += len(result.all())

    with engine.connect() as connection:
        pending = connection.execute(
            select(features.c.id, features.c.canonical_text)
            .outerjoin(embeddings, and_(
                embeddings.c.feature_id == features.c.id,
                embeddings.c.embedding_model == embedder.model_name,
            ))
            .where(
                features.c.review_id.in_(cohort_ids),
                features.c.extraction_version == extraction_version,
                embeddings.c.id.is_(None),
            )
            .order_by(features.c.id)
        ).all()

    embedding_count = 0
    if pending:
        vectors = embedder.embed_batch([row.canonical_text for row in pending])
        with engine.begin() as connection:
            result = connection.execute(
                insert(embeddings).on_conflict_do_nothing(
                    index_elements=[embeddings.c.feature_id, embeddings.c.embedding_model]
                ).returning(embeddings.c.id),
                [
                    dict(feature_id=row.id, embedding_model=embedder.model_name, embedding=vector)
                    for row, vector in zip(pending, vectors, strict=True)
                ],
            )
            embedding_count = len(result.all())

    return {
        "cohort": len(cohort),
        "features_added": feature_count,
        "embeddings_added": embedding_count,
    }
