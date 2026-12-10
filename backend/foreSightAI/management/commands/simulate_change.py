"""Run a review-grounded prototype simulation and emit an inspectable JSON result."""

import json
from pathlib import Path
from sqlite3 import Error as CheckpointError

from django.core.management.base import BaseCommand, CommandError
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from foresightai.config import configuration as config
from foresightai.database.models import ReviewFeature
from foresightai.feature_extraction.llm_client import GeminiClient
from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.personas.report import load_persona_report
from foresightai.simulation.change_analysis import analyze_change
from foresightai.simulation.checkpoint import ReactionCheckpoint
from foresightai.simulation.evidence import match_evidence
from foresightai.simulation.orchestrator import simulate_reactions
from foresightai.simulation.results import build_simulation_result


class Command(BaseCommand):
    help = "Simulate a proposed change with the personas in a saved experiment report."

    def add_arguments(self, parser):
        parser.add_argument("change", help="Proposed software product change")
        parser.add_argument("--persona-report", type=Path, required=True)
        parser.add_argument("--model", default=config.LLM_MODEL)
        parser.add_argument("--output", type=Path, help="Create a new JSON result file")
        parser.add_argument("--checkpoint", type=Path, help="Reuse validated reactions from this local file")

    def handle(self, *args, **options):
        from foresightai.database.connection import engine

        output = options["output"]
        if output is not None and output.exists():
            raise CommandError("The output path already exists. Choose a new file.")
        if not config.GOOGLE_API_KEY:
            raise CommandError("Configure GEMINI_API_KEY before running a simulation.")

        try:
            report = load_persona_report(options["persona_report"])
            configuration = report.configuration()
            change = analyze_change(options["change"])
        except (OSError, ValueError):
            raise CommandError("Invalid persona report or proposed change.") from None

        features = ReviewFeature.__table__
        try:
            with engine.connect() as connection:
                rows = connection.execute(
                    select(features.c.review_id, features.c.extracted_features).where(
                        features.c.review_id.in_(report.review_ids),
                        features.c.extraction_version == report.extraction_version,
                    )
                ).all()
            historical = {
                row.review_id: ReviewFeatureExtraction.model_validate(row.extracted_features)
                for row in rows
            }
            evidence = match_evidence(change, report, configuration, historical)
        except (SQLAlchemyError, ValidationError, ValueError):
            raise CommandError("Could not load the report's historical evidence cohort.") from None

        model = options["model"]
        try:
            provider = GeminiClient(
                api_key=config.GOOGLE_API_KEY,
                model=model,
                thinking_level=config.LLM_THINKING_LEVEL,
                max_output_tokens=config.FEATURE_EXTRACTION_MAX_OUTPUT_TOKENS,
            )
            checkpoint_path = options.get("checkpoint")
            checkpoint = ReactionCheckpoint(checkpoint_path, model) if checkpoint_path else None
            reactions = simulate_reactions(
                provider.generate, configuration, change, evidence, checkpoint=checkpoint
            )
        except CheckpointError:
            raise CommandError("Could not read or write the simulation checkpoint.") from None
        except APIError as exc:
            raise CommandError(f"Simulation provider returned HTTP {exc.code}.") from None
        except (ValueError, RuntimeError):
            raise CommandError("Simulation failed to generate a valid persona reaction.") from None

        result = build_simulation_result(report, configuration, change, evidence, reactions, model)
        payload = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
        if output is None:
            self.stdout.write(payload)
            return
        try:
            with output.open("x", encoding="utf-8") as destination:
                destination.write(payload + "\n")
        except OSError:
            raise CommandError("Could not write the simulation result file.") from None
        self.stdout.write(f"Saved simulation {result['simulation_id']} to {output}")
