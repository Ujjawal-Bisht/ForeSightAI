from pathlib import Path

import pytest
from pydantic import ValidationError

from foresightai.personas.report import PersonaReport, load_persona_report


PILOT_PATH = Path(__file__).resolve().parents[2] / "reports" / (
    "persona_pilot_v1-222ee4318a1e9a158ba591a8d4e20131.json"
)


def test_real_persona_report_defaults_to_three_personas():
    report = load_persona_report(PILOT_PATH)
    configuration = report.configuration()
    assert configuration.k == 3
    assert len(report.review_ids) == 20
    assert len(configuration.personas) == 3
    assert sum(persona.review_count for persona in configuration.personas) == 20


def test_report_rejects_a_representative_from_another_cluster():
    report = load_persona_report(PILOT_PATH).model_dump()
    run = report["runs"][0]
    foreign_index = next(i for i, cluster in enumerate(run["assignments"]) if cluster != 0)
    run["personas"][0]["representative_review_ids"] = [report["review_ids"][foreign_index]]

    with pytest.raises(ValidationError, match="outside its assigned persona"):
        PersonaReport.model_validate(report)
