"""Run a local review-level sentiment benchmark before backend integration."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from sqlalchemy import case, cast, func, select, String
from sqlalchemy.exc import SQLAlchemyError
from threadpoolctl import threadpool_limits

from foresightai.database.models import Review
from foresightai.feature_extraction.embeddings import DEFAULT_EMBEDDING_MODEL, SentenceEmbeddingModel
from foresightai.validation.held_out import evaluate_held_out_set


class Command(BaseCommand):
    help = "Evaluate K-Means sentiment agreement on a stratified 20% Software review holdout."

    def add_arguments(self, parser):
        parser.add_argument("--per-class", type=int, default=60)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        from foresightai.database.connection import engine

        per_class = options["per_class"]
        seed = options["seed"]
        output = options["output"]
        if not 5 <= per_class <= 500 or not 0 <= seed < 2**32:
            raise CommandError("Set per-class between 5 and 500 and use a valid 32-bit seed.")
        if output is not None and output.exists():
            raise CommandError("The output path already exists. Choose a new file.")

        reviews = Review.__table__
        label = case((reviews.c.rating < 3, "negative"), (reviews.c.rating > 3, "positive"),
                     else_="neutral")
        ranked = select(
            reviews.c.id, reviews.c.rating, reviews.c.text_normalized,
            func.row_number().over(
                partition_by=label,
                order_by=(func.md5(func.concat(cast(reviews.c.id, String), ":", str(seed))),
                          reviews.c.id),
            ).label("rank"),
        ).where(func.length(func.btrim(reviews.c.text_normalized)) > 0).subquery()
        query = (
            select(ranked.c.id, ranked.c.rating, ranked.c.text_normalized)
            .where(ranked.c.rank <= per_class)
            .order_by(ranked.c.id)
        )
        try:
            with engine.connect() as connection:
                rows = connection.execute(query).all()
        except SQLAlchemyError:
            raise CommandError("Could not read the Software review sample.") from None

        try:
            model = SentenceEmbeddingModel()
            vectors = model.embed_batch([row.text_normalized for row in rows])
            with threadpool_limits(limits=1):
                result = evaluate_held_out_set(
                    [row.id for row in rows], [row.rating for row in rows], vectors, seed=seed
                )
        except (ValueError, OSError, RuntimeError) as exc:
            raise CommandError(f"Holdout evaluation failed: {type(exc).__name__}.") from None

        payload = json.dumps({
            "embedding_model": DEFAULT_EMBEDDING_MODEL,
            "sample_per_class_requested": per_class,
            **result,
        }, indent=2, allow_nan=False)
        if output is None:
            self.stdout.write(payload)
            return
        try:
            with output.open("x", encoding="utf-8") as destination:
                destination.write(payload + "\n")
        except OSError:
            raise CommandError("Could not write the holdout report.") from None
        self.stdout.write(f"Saved {len(rows)}-review holdout benchmark to {output}")
