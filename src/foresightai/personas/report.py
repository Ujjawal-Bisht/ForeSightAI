"""Load the cohort and persona configuration emitted by build_personas."""

from pathlib import Path
from typing import Self

from pydantic import BaseModel, Field, model_validator


class PilotPersona(BaseModel):
    cluster: int
    review_count: int = Field(gt=0)
    review_share: float = Field(gt=0, le=1)
    sentiment_counts: dict[str, int]
    top_aspects: list[tuple[str, int]]
    top_pain_points: list[tuple[str, int]]
    top_preferences: list[tuple[str, int]]
    representative_review_ids: list[int]


class PersonaConfiguration(BaseModel):
    k: int = Field(ge=3)
    assignments: list[int]
    personas: list[PilotPersona]


class PersonaReport(BaseModel):
    extraction_version: str
    embedding_model: str
    seed: int
    review_ids: list[int] = Field(min_length=4)
    runs: list[PersonaConfiguration] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_membership(self) -> Self:
        if len(set(self.review_ids)) != len(self.review_ids):
            raise ValueError("Review IDs in the cohort must be unique.")
        if len({run.k for run in self.runs}) != len(self.runs):
            raise ValueError("Persona counts in the report must be unique.")
        for run in self.runs:
            if len(run.assignments) != len(self.review_ids):
                raise ValueError(f"The k={run.k} assignment count does not match the cohort.")
            if sorted(persona.cluster for persona in run.personas) != list(range(run.k)):
                raise ValueError(f"The k={run.k} persona identifiers do not match the configuration.")
            if set(run.assignments) != set(range(run.k)):
                raise ValueError(f"The k={run.k} assignments do not cover the configured personas.")
            members_by_cluster = {cluster: set() for cluster in range(run.k)}
            for review_id, cluster in zip(self.review_ids, run.assignments, strict=True):
                members_by_cluster[cluster].add(review_id)
            for persona in run.personas:
                members = members_by_cluster[persona.cluster]
                if persona.review_count != len(members):
                    raise ValueError("Persona review count does not match its assignments.")
                if abs(persona.review_share - len(members) / len(self.review_ids)) > 1e-9:
                    raise ValueError("Persona review share does not match its assignments.")
                if not members.issuperset(persona.representative_review_ids):
                    raise ValueError("A representative review is outside its assigned persona.")
        return self

    def configuration(self, k: int = 3) -> PersonaConfiguration:
        for run in self.runs:
            if run.k == k:
                return run
        raise ValueError(f"The report contains no k={k} configuration.")


def load_persona_report(path: Path) -> PersonaReport:
    return PersonaReport.model_validate_json(path.read_text(encoding="utf-8-sig"))
