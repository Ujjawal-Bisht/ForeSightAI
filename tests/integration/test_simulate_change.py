"""Exercise the full Django simulation command without a provider call."""

import json
from contextlib import contextmanager
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management.base import CommandError

from backend.foreSightAI.management.commands import simulate_change
from foresightai.feature_extraction.schema import AspectSignal, ReviewFeatureExtraction
from foresightai.personas.report import load_persona_report

PILOT_REPORT = simulate_change.config.BASE_DIR / "reports" / (
    "persona_pilot_v1-222ee4318a1e9a158ba591a8d4e20131.json"
)


def test_startup_scenario_saves_both_rounds_and_review_evidence(tmp_path, monkeypatch):
    report = load_persona_report(PILOT_REPORT)
    rows = []
    for index, review_id in enumerate(report.review_ids):
        features = ReviewFeatureExtraction(
            overall_sentiment="neutral",
            aspects=[AspectSignal(aspect="General performance", sentiment="mixed")] if index == 0 else [],
            pain_points=[], preferences=[], feature_requests=[], behavioral_signals=[],
        )
        rows.append(SimpleNamespace(review_id=review_id, extracted_features=features.model_dump()))

    @contextmanager
    def connect():
        yield SimpleNamespace(execute=lambda query: SimpleNamespace(all=lambda: rows))

    prompts = []

    def generate(prompt):
        context = json.loads(prompt.split("\nContext:\n", 1)[1])
        prompts.append(context)
        revision = context["initial_reaction"] is not None
        return json.dumps({
            "stance": "accept",
            "strength": 3,
            "reasoning": "Faster startup could improve the experience.",
            "benefits": ["Shorter wait"],
            "concerns": ["Confirm the result across devices."],
            "evidence_review_ids": [context["historical_aspect_signals"][0]["review_id"]],
            "revision_reason": "The peer concerns warrant a device check." if revision else None,
        })

    monkeypatch.setattr(simulate_change.config, "GOOGLE_API_KEY", "test")
    monkeypatch.setattr(simulate_change, "GeminiClient", lambda **kwargs: SimpleNamespace(generate=generate))
    monkeypatch.setattr("foresightai.database.connection.engine", SimpleNamespace(connect=connect))
    output = tmp_path / "startup.json"
    command = simulate_change.Command(stdout=StringIO())
    options = {
        "persona_report": PILOT_REPORT,
        "change": "Reduce application startup time from eight seconds to three.",
        "model": "test",
        "output": output,
    }
    command.handle(**options)

    result = json.loads(output.read_text(encoding="utf-8"))
    assert len(prompts) == 6
    assert result["persona_configuration"]["k"] == 3
    assert result["historical_evidence"]["level"] == "none"
    assert result["historical_evidence"]["related_only_review_count"] == 1
    assert result["recommendation"]["decision"] == "Revise"
    for persona in result["simulation_prediction"]["personas"]:
        assert len(persona["peers_seen"]) == 2
        assert persona["initial"]["revision_reason"] is None
        assert persona["revised"]["revision_reason"] is not None

    with pytest.raises(CommandError, match="already exists"):
        command.handle(**options)
    assert len(prompts) == 6
