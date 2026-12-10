"""Build a persona experiment report from persisted Stage 2 data."""

import json
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from foresightai.database.models import ReviewEmbedding, ReviewFeature
from foresightai.feature_extraction.embeddings import DEFAULT_EMBEDDING_MODEL
from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.feature_extraction.vectors import (
    SENTIMENTS,
    SENTIMENT_WEIGHT,
    VECTOR_VERSION,
    build_review_vectors,
)
from foresightai.personas.clustering import KMEANS_INITIALIZATIONS, PERSONA_COUNTS, sweep_kmeans
from foresightai.personas.profiles import describe_personas


class Command(BaseCommand):
    help = "Build a JSON persona experiment report from one extraction and embedding version."

    def add_arguments(self, parser):
        parser.add_argument("--extraction-version", required=True)
        parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
        parser.add_argument("--limit", type=int, default=500)
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args, **options):
        limit = options["limit"]
        seed = options["seed"]
        if not 4 <= limit <= 2_000:
            raise CommandError("The review limit must be between 4 and 2000.")
        if not 0 <= seed < 2**32:
            raise CommandError("The seed must be between 0 and 4294967295.")

        from foresightai.database.connection import engine

        features = ReviewFeature.__table__
        embeddings = ReviewEmbedding.__table__
        version = options["extraction_version"]
        model = options["embedding_model"]
        query = (
            select(features.c.review_id, features.c.extracted_features, embeddings.c.embedding)
            .join(embeddings, embeddings.c.feature_id == features.c.id)
            .where(features.c.extraction_version == version, embeddings.c.embedding_model == model)
            .order_by(features.c.review_id)
            .limit(limit)
        )
        try:
            with engine.connect() as connection:
                rows = connection.execute(query).all()
        except SQLAlchemyError:
            raise CommandError("Could not read the stored review features and embeddings.") from None

        if len(rows) < 4:
            raise CommandError(f"Found {len(rows)} matching reviews. At least four are required.")

        review_ids = [row.review_id for row in rows]
        try:
            extracted = [ReviewFeatureExtraction.model_validate(row.extracted_features) for row in rows]
        except ValidationError:
            raise CommandError("Stored review features failed schema validation.") from None
        try:
            vectors = build_review_vectors(extracted, [row.embedding for row in rows])
            runs = sweep_kmeans(vectors, seed=seed)
        except ValueError as exc:
            raise CommandError(str(exc)) from None

        self.stdout.write(json.dumps({
            "extraction_version": version,
            "embedding_model": model,
            "vector_version": VECTOR_VERSION,
            "sentiment_columns": SENTIMENTS,
            "sentiment_weight": SENTIMENT_WEIGHT,
            "review_ids": review_ids,
            "algorithm": "KMeans",
            "seed": seed,
            "n_init": KMEANS_INITIALIZATIONS,
            "skipped_k": sorted(set(PERSONA_COUNTS) - {run.k for run in runs}),
            "runs": [
                {
                    "k": run.k,
                    "inertia": run.inertia,
                    "silhouette": run.silhouette,
                    "assignments": run.labels.tolist(),
                    "personas": [
                        asdict(persona) for persona in describe_personas(run, vectors, review_ids, extracted)
                    ],
                }
                for run in runs
            ],
        }, indent=2))
