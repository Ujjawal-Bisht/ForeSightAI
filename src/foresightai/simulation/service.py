"""Shared entry point for CLI and queued simulations."""

from pathlib import Path
from sqlite3 import Error as CheckpointError

from google.genai.errors import APIError
from httpx import RequestError, TimeoutException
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


class SimulationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def run_simulation(
    description: str,
    report_path: Path,
    model: str,
    *,
    provider_factory=None,
    checkpoint_path: Path | None = None,
) -> dict:
    try:
        change = analyze_change(description)
    except ValueError:
        raise SimulationError("invalid_change", "A proposed product change is required.") from None
    try:
        report = load_persona_report(report_path)
        configuration = report.configuration()
    except (OSError, ValueError):
        raise SimulationError("personas_unavailable", "A valid persona configuration is unavailable.") from None
    if not config.GOOGLE_API_KEY:
        raise SimulationError("provider_unavailable", "The simulation provider is not configured.")

    from foresightai.database.connection import engine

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
        raise SimulationError("evidence_unavailable", "The historical review cohort is unavailable.") from None

    try:
        provider = (provider_factory or GeminiClient)(
            api_key=config.GOOGLE_API_KEY,
            model=model,
            thinking_level=config.LLM_THINKING_LEVEL,
            max_output_tokens=config.FEATURE_EXTRACTION_MAX_OUTPUT_TOKENS,
            timeout_seconds=config.LLM_TIMEOUT,
        )
        checkpoint = ReactionCheckpoint(checkpoint_path, model) if checkpoint_path else None
        reactions = simulate_reactions(
            provider.generate, configuration, change, evidence, checkpoint=checkpoint
        )
    except CheckpointError:
        raise SimulationError("checkpoint_error", "The simulation checkpoint is unavailable.") from None
    except (TimeoutError, TimeoutException):
        raise SimulationError("provider_timeout", "The simulation provider timed out.") from None
    except APIError as exc:
        if exc.code in (408, 504):
            raise SimulationError("provider_timeout", "The simulation provider timed out.") from None
        raise SimulationError("provider_error", "The simulation provider could not complete the request.") from None
    except RequestError:
        raise SimulationError("provider_error", "The simulation provider could not be reached.") from None
    except (ValueError, RuntimeError):
        raise SimulationError("invalid_reaction", "The provider did not generate a valid persona reaction.") from None

    return build_simulation_result(report, configuration, change, evidence, reactions, model)
