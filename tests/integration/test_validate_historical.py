import json
from contextlib import contextmanager
from datetime import datetime, timezone
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management.base import CommandError

from backend.foreSightAI.management.commands import validate_historical
from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.personas.report import load_persona_report


ROOT = validate_historical.config.BASE_DIR
PERSONA_REPORT = ROOT / "reports/persona_pilot_v1-222ee4318a1e9a158ba591a8d4e20131.json"
CASE_SET = ROOT / "config/historical_software_cases.json"


def test_full_historical_grid_keeps_outcomes_out_of_prompts_and_can_be_rescored(tmp_path, monkeypatch):
    report = load_persona_report(PERSONA_REPORT)
    features = ReviewFeatureExtraction(
        overall_sentiment="neutral", aspects=[], pain_points=[], preferences=[],
        feature_requests=[], behavioral_signals=[],
    )
    rows = [
        SimpleNamespace(review_id=review_id, extracted_features=features.model_dump(),
                        timestamp=datetime(2020, 1, 1, tzinfo=timezone.utc))
        for review_id in report.review_ids
    ]

    @contextmanager
    def connect():
        yield SimpleNamespace(execute=lambda query: SimpleNamespace(all=lambda: rows))

    prompts = []

    def generate(prompt):
        assert "observed_sentiment" not in prompt
        assert "observed_outcome" not in prompt
        assert "observation_scope" not in prompt
        context = json.loads(prompt.split("\nContext:\n", 1)[1])
        assert context["change"]["description"] in case_proposals
        prompts.append(context)
        return json.dumps({
            "stance": "neutral",
            "strength": 2,
            "reasoning": "The proposed change could appeal to some users.",
            "benefits": [],
            "concerns": ["Insufficient historical evidence."],
            "evidence_review_ids": [],
            "revision_reason": "The peers did not add direct evidence." if context["initial_reaction"] else None,
        })

    case_proposals = {row["proposal"] for row in json.loads(CASE_SET.read_text(encoding="ascii"))}
    monkeypatch.setattr(validate_historical.config, "GOOGLE_API_KEY", "synthetic")
    monkeypatch.setattr(validate_historical, "GeminiClient", lambda **kwargs: SimpleNamespace(generate=generate))
    monkeypatch.setattr("foresightai.database.connection.engine", SimpleNamespace(connect=connect))
    command = validate_historical.Command(stdout=StringIO())
    options = dict(cases=CASE_SET, persona_report=PERSONA_REPORT, run_directory=tmp_path,
                   model="mock", k=None, checkpoint=None)
    command.handle(**options, score_only=False)
    generated = len(prompts)
    assert 0 < generated <= 702
    assert len(list(tmp_path.glob("*-k[0-9]*.json"))) == 40
    score_path = next(tmp_path.glob("summary*.json"))
    summary = json.loads(score_path.read_text(encoding="utf-8"))
    assert [row["k"] for row in summary["runs"]] == list(range(3, 16))
    assert summary["best_k_in_panel"] == list(range(3, 16))
    assert all(row["case_count"] == 3 for row in summary["runs"])

    command.handle(**options, score_only=True)
    assert len(prompts) == generated
    assert json.loads(score_path.read_text(encoding="utf-8")) == summary

    rows[0].timestamp = datetime(2024, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(CommandError, match="predates"):
        command.handle(**options, score_only=True)
