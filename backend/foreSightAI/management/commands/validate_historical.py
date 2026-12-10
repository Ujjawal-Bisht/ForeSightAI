"""Evaluate the simulator against a fixed panel of documented product changes."""

import csv
import json
from pathlib import Path
from sqlite3 import Error as CheckpointError

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from google.genai.errors import APIError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from foresightai.config import configuration as config
from foresightai.database.models import Review, ReviewFeature
from foresightai.feature_extraction.llm_client import GeminiClient
from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.personas.clustering import PERSONA_COUNTS
from foresightai.personas.report import load_persona_report
from foresightai.simulation.change_analysis import analyze_change
from foresightai.simulation.checkpoint import ReactionCheckpoint
from foresightai.simulation.evidence import match_evidence
from foresightai.simulation.orchestrator import simulate_reactions
from foresightai.simulation.results import build_simulation_result
from foresightai.validation.evaluator import (
    evaluate_against_historical_cases,
    find_optimal_k,
    load_historical_cases,
)


def _write_json(path: Path, payload: dict) -> None:
    with path.open("x", encoding="utf-8") as destination:
        json.dump(payload, destination, indent=2, allow_nan=False)
        destination.write("\n")


class Command(BaseCommand):
    help = "Run or score a historical-case sweep using one versioned review cohort."

    def add_arguments(self, parser):
        parser.add_argument("--cases", type=Path, default=config.BASE_DIR / "config/historical_software_cases.json")
        parser.add_argument("--persona-report", type=Path, required=True)
        parser.add_argument("--run-directory", type=Path, required=True)
        parser.add_argument("--model", default=config.LLM_MODEL)
        parser.add_argument("--k", action="append", type=int, choices=PERSONA_COUNTS)
        parser.add_argument("--checkpoint", type=Path)
        parser.add_argument("--store", action="store_true", help="Persist evaluated cases and results through Django")
        parser.add_argument("--score-only", action="store_true", help="Read saved predictions without provider calls")

    def handle(self, *args, **options):
        from foresightai.database.connection import engine

        case_path = options["cases"]
        directory = options["run_directory"]
        model = options["model"]
        k_values = sorted(set(options["k"] or PERSONA_COUNTS))
        if not options["score_only"] and not config.GOOGLE_API_KEY:
            raise CommandError("Configure GEMINI_API_KEY before generating historical predictions.")

        try:
            cases = load_historical_cases(case_path)
            report_path = options["persona_report"]
            raw_report = json.loads(report_path.read_text(encoding="utf-8-sig"))
            report = load_persona_report(report_path)
            silhouettes = {run["k"]: run["silhouette"] for run in raw_report["runs"]}
            configurations = [report.configuration(k) for k in k_values]
            directory.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError, KeyError):
            raise CommandError("Invalid historical cases, persona report, or run directory.") from None

        reviews = Review.__table__
        features = ReviewFeature.__table__
        try:
            with engine.connect() as connection:
                rows = connection.execute(
                    select(features.c.review_id, features.c.extracted_features, reviews.c.timestamp)
                    .join(reviews, reviews.c.id == features.c.review_id)
                    .where(
                        features.c.review_id.in_(report.review_ids),
                        features.c.extraction_version == report.extraction_version,
                    )
                ).all()
            if set(report.review_ids) != {row.review_id for row in rows}:
                raise ValueError("Historical cohort is incomplete.")
            if any(row.timestamp is None for row in rows):
                raise ValueError("Historical cohort has reviews without timestamps.")
            latest = max(row.timestamp.date() for row in rows)
            if latest >= min(case.announcement_date for case in cases):
                raise ValueError("The cohort contains reviews dated after a case announcement cutoff.")
            historical = {
                row.review_id: ReviewFeatureExtraction.model_validate(row.extracted_features)
                for row in rows
            }
        except (SQLAlchemyError, ValueError):
            raise CommandError("Could not verify that the review cohort predates all selected cases.") from None

        provider = None
        checkpoint = None
        if not options["score_only"]:
            provider = GeminiClient(
                api_key=config.GOOGLE_API_KEY, model=model,
                thinking_level=config.LLM_THINKING_LEVEL,
                max_output_tokens=config.FEATURE_EXTRACTION_MAX_OUTPUT_TOKENS,
            )
            try:
                checkpoint = ReactionCheckpoint(
                    options["checkpoint"] or directory / "reactions.sqlite3", model
                )
            except CheckpointError:
                raise CommandError("Could not initialize the local reaction checkpoint.") from None

        artifacts = []
        for configuration in configurations:
            for case in cases:
                destination = directory / f"{case.case_id}-k{configuration.k}.json"
                try:
                    if destination.exists():
                        artifact = json.loads(destination.read_text(encoding="utf-8-sig"))
                        simulation = artifact["simulation"]
                        provenance = simulation["persona_configuration"]
                        if (
                            artifact["case_id"] != case.case_id or simulation["reaction_model"] != model
                            or simulation["change_analysis"]["description"] != case.proposal
                            or provenance["k"] != configuration.k or provenance["seed"] != report.seed
                            or provenance["review_ids"] != report.review_ids
                            or provenance["extraction_version"] != report.extraction_version
                            or provenance["embedding_model"] != report.embedding_model
                        ):
                            raise ValueError("Existing simulation uses different experiment inputs.")
                    else:
                        if provider is None:
                            raise CommandError(f"Missing saved prediction for {case.case_id}, k={configuration.k}.")
                        change = analyze_change(case.proposal)
                        evidence = match_evidence(change, report, configuration, historical)
                        reactions = simulate_reactions(
                            provider.generate, configuration, change, evidence, checkpoint=checkpoint
                        )
                        artifact = {
                            "case_id": case.case_id,
                            "simulation": build_simulation_result(
                                report, configuration, change, evidence, reactions, model
                            ),
                        }
                        _write_json(destination, artifact)
                    artifacts.append(artifact)
                    self.stdout.write(f"Verified {case.case_id}, k={configuration.k}.")
                except APIError as exc:
                    raise CommandError(
                        f"Provider returned HTTP {exc.code} at {case.case_id}, k={configuration.k}. "
                        "Completed predictions are available for resuming."
                    ) from None
                except (CheckpointError, KeyError, OSError, RuntimeError, ValueError):
                    raise CommandError(
                        f"Could not complete historical prediction for {case.case_id}, k={configuration.k}."
                    ) from None

        try:
            scores = evaluate_against_historical_cases(cases, artifacts)
        except (KeyError, ValueError):
            raise CommandError("Historical prediction artifacts failed validation.") from None
        for score in scores:
            score["training_silhouette"] = silhouettes[score["k"]]

        suffix = "-".join(map(str, k_values))
        summary = {
            "method": "historical-reaction-label-agreement-v1",
            "model": model,
            "latest_cohort_review_date": latest.isoformat(),
            "cases": [case.model_dump(mode="json") for case in cases],
            "runs": scores,
            "best_k_in_panel": find_optimal_k(scores) if len(scores) > 1 else [],
        }
        try:
            summary_path = directory / f"summary-k{suffix}.json"
            summary_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            table_path = directory / f"scores-k{suffix}.csv"
            with table_path.open("w", newline="", encoding="utf-8") as destination:
                writer = csv.writer(destination)
                writer.writerow(("k", "training_silhouette", "initial_accuracy", "revised_accuracy", "case_count"))
                for run in scores:
                    writer.writerow((run["k"], run["training_silhouette"], run["initial"]["accuracy"],
                                     run["revised"]["accuracy"], run["case_count"]))
        except OSError:
            raise CommandError("Could not write the historical validation summary.") from None
        self.stdout.write(f"Saved historical validation summary to {summary_path}")
        if options.get("store"):
            from ...validation_storage import persist_historical_evaluation

            try:
                inserted = persist_historical_evaluation(summary["cases"], scores, artifacts)
            except DatabaseError:
                raise CommandError("Could not store the historical validation results.") from None
            self.stdout.write(f"Stored {inserted} new historical validation results.")
