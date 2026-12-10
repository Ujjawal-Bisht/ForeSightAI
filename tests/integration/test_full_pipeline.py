"""Run the full research pipeline from JSONL to stored historical validation."""

import json
import re
import subprocess
import sys
from contextlib import contextmanager
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from langdetect import DetectorFactory
from threadpoolctl import threadpool_limits

from backend.foreSightAI.management.commands import (
    build_personas,
    extract_review_features,
    simulate_change,
    validate_historical,
    validate_holdout,
)
from foresightai.database.connection import engine
from foresightai.feature_extraction.embeddings import (
    DEFAULT_EMBEDDING_MODEL,
    SentenceEmbeddingModel,
)
from foresightai.ingestion.batch import ingest_reviews


ROOT = Path(__file__).resolve().parents[2]
REVIEW_COUNT = 30
PROPOSAL = "Reduce application startup time from eight seconds to three."
REVIEW_GROUPS = (
    (5, "positive", "startup time", "The startup time is short and the software works well."),
    (1, "negative", "reliability", "The software keeps crashing and its reliability is very poor."),
    (3, "neutral", "pricing", "The pricing is about average for this type of software."),
)


def _review_marker(text):
    match = re.search(r"review marker (\d+)", text)
    assert match is not None
    return int(match.group(1))


class DeterministicEmbeddingBackend:
    def get_embedding_dimension(self):
        return 384

    def encode(self, texts, *, normalize_embeddings, **options):
        vectors = []
        for text in texts:
            marker = _review_marker(text)
            vector = np.zeros(384, dtype=np.float32)
            vector[marker % len(REVIEW_GROUPS)] = 1
            vector[3 + marker] = 0.01
            if normalize_embeddings:
                vector /= np.linalg.norm(vector)
            vectors.append(vector)
        return np.asarray(vectors)


def _assert_django_storage(summary, artifact):
    """Use a separate Django process with temporary copies of the managed tables."""
    script = """
import json
import sys

from django.db import connection, transaction
from foreSightAI.models import HistoricalCase, ValidationResult
from foreSightAI.validation_storage import persist_historical_evaluation

summary, artifact = json.load(sys.stdin)
with transaction.atomic():
    with connection.cursor() as cursor:
        for model in (HistoricalCase, ValidationResult):
            table = connection.ops.quote_name(model._meta.db_table)
            cursor.execute(
                f'CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP'
            )
    arguments = (summary['cases'], summary['runs'], [artifact])
    assert persist_historical_evaluation(*arguments) == 1
    assert persist_historical_evaluation(*arguments) == 0
    stored = ValidationResult.objects.select_related('case').get()
    assert str(stored.simulation_id) == artifact['simulation']['simulation_id']
    assert stored.case_id == artifact['case_id']
    assert stored.observed_sentiment == stored.revised_sentiment == 'positive'
    assert stored.case_snapshot['sources'] == summary['cases'][0]['sources']
"""
    result = subprocess.run(
        [sys.executable, "-B", "backend/manage.py", "shell", "-c", script],
        cwd=ROOT,
        input=json.dumps([summary, artifact]),
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.integration
def test_software_pipeline_from_jsonl_to_persisted_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(DetectorFactory, "seed", 0)
    records = []
    for marker in range(REVIEW_COUNT):
        rating, _, _, text = REVIEW_GROUPS[marker % len(REVIEW_GROUPS)]
        records.append({
            "rating": rating,
            "text": f"<p>{text} This is review marker {marker} for the review test.</p>",
            "user_id": f"fixture-user-{marker}",
            "timestamp": "2020-01-01T00:00:00Z",
        })
    records.extend([records[0], {**records[0], "rating": 9}])
    dataset = tmp_path / "reviews.jsonl"
    dataset.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")

    embedding_model = SentenceEmbeddingModel(model=DeterministicEmbeddingBackend())
    extraction_requests = []
    reaction_requests = []

    def generate_features(prompt):
        marker = _review_marker(prompt)
        assert "<p>" not in prompt
        extraction_requests.append(marker)
        _, sentiment, aspect, _ = REVIEW_GROUPS[marker % len(REVIEW_GROUPS)]
        return json.dumps({
            "overall_sentiment": sentiment,
            "aspects": [{"aspect": aspect, "sentiment": sentiment}],
            "pain_points": [],
            "preferences": [],
            "feature_requests": [],
            "behavioral_signals": [f"review marker {marker}"],
        })

    def generate_reaction(prompt):
        context = json.loads(prompt.split("\nContext:\n", 1)[1])
        assert context["change"]["description"] == PROPOSAL
        assert "observed_outcome" not in context
        reaction_requests.append(context)
        revised = context["initial_reaction"] is not None
        return json.dumps({
            "stance": "accept",
            "strength": 4 if revised else 3,
            "reasoning": "A shorter startup time would reduce waiting.",
            "benefits": ["Less waiting"],
            "concerns": ["Test startup on older hardware."],
            "evidence_review_ids": [context["historical_aspect_signals"][0]["review_id"]],
            "revision_reason": "Peer feedback increased the expected benefit." if revised else None,
        })

    monkeypatch.setattr(extract_review_features.config, "GOOGLE_API_KEY", "test-only")
    monkeypatch.setattr(
        extract_review_features, "GeminiClient",
        lambda **options: SimpleNamespace(generate=generate_features),
    )
    monkeypatch.setattr(extract_review_features, "SentenceEmbeddingModel", lambda: embedding_model)
    monkeypatch.setattr(validate_holdout, "SentenceEmbeddingModel", lambda: embedding_model)
    for command in (simulate_change, validate_historical):
        monkeypatch.setattr(
            command, "GeminiClient", lambda **options: SimpleNamespace(generate=generate_reaction)
        )

    with engine.begin() as connection:
        for table in ("reviews", "review_features", "review_embeddings"):
            connection.exec_driver_sql(
                f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP"
            )

        @contextmanager
        def connect():
            yield connection

        @contextmanager
        def begin():
            with connection.begin_nested():
                yield connection

        monkeypatch.setattr(
            "foresightai.database.connection.engine", SimpleNamespace(connect=connect, begin=begin)
        )

        chunks = list(ingest_reviews(connection, dataset, chunk_size=10))
        assert sum(chunk["inserted_records"] for chunk in chunks) == REVIEW_COUNT
        assert sum(chunk["duplicate_records"] for chunk in chunks) == 1
        assert sum(chunk["rejected_records"] for chunk in chunks) == 1

        extraction_output = StringIO()
        extraction = extract_review_features.Command(stdout=extraction_output)
        extraction.handle(limit=REVIEW_COUNT, model="test-extractor")
        first_output = extraction_output.getvalue()
        version = re.search(r"extraction (v1-[a-f0-9]{32})", first_output).group(1)
        assert f"'features_added': {REVIEW_COUNT}" in first_output
        assert f"'embeddings_added': {REVIEW_COUNT}" in first_output
        extraction.handle(limit=REVIEW_COUNT, model="test-extractor")
        assert sorted(extraction_requests) == list(range(REVIEW_COUNT))

        persona_output = StringIO()
        with threadpool_limits(limits=1):
            build_personas.Command(stdout=persona_output).handle(
                extraction_version=version, embedding_model=DEFAULT_EMBEDDING_MODEL,
                limit=REVIEW_COUNT, seed=42,
            )
        report = json.loads(persona_output.getvalue())
        assert len(report["review_ids"]) == REVIEW_COUNT
        assert [run["k"] for run in report["runs"]] == list(range(3, 16))
        assert sorted(persona["review_count"] for persona in report["runs"][0]["personas"]) == [10] * 3
        persona_path = tmp_path / "personas.json"
        persona_path.write_text(persona_output.getvalue(), encoding="utf-8")

        simulation_path = tmp_path / "simulation.json"
        simulate_change.Command(stdout=StringIO()).handle(
            change=PROPOSAL, persona_report=persona_path, model="test-reactor", output=simulation_path
        )
        simulation = json.loads(simulation_path.read_text(encoding="utf-8"))
        assert simulation["persona_configuration"]["review_ids"] == report["review_ids"]
        assert simulation["historical_evidence"]["direct_review_count"] == 10
        personas = simulation["simulation_prediction"]["personas"]
        assert len(personas) == 3
        assert len(reaction_requests) == 6
        assert all(row["initial"]["strength"] == 3 and row["revised"]["strength"] == 4 for row in personas)
        assert all(len(row["peers_seen"]) == 2 for row in personas)
        assert simulation["simulation_prediction"]["weighted_score_change"] == pytest.approx(0.2)
        assert simulation["recommendation"]["decision"] == "Revise"

        holdout = StringIO()
        validate_holdout.Command(stdout=holdout).handle(per_class=10, seed=42, output=None)
        holdout_results = json.loads(holdout.getvalue())
        assert len(holdout_results["test_review_ids"]) == 6
        assert set(holdout_results["training_review_ids"]).isdisjoint(holdout_results["test_review_ids"])
        assert holdout_results["runs"][0]["accuracy"] == 1

        cases_path = tmp_path / "cases.json"
        cases_path.write_text(json.dumps([{
            "case_id": "synthetic-startup",
            "product": "Synthetic software",
            "announcement_date": "2021-01-01",
            "proposal": PROPOSAL,
            "observed_sentiment": "positive",
            "observed_outcome": "Synthetic fixture for pipeline verification.",
            "observation_scope": "Test fixture only",
            "sources": ["https://example.com/source-1", "https://example.com/source-2"],
        }]), encoding="utf-8")
        historical_dir = tmp_path / "historical"
        historical = validate_historical.Command(stdout=StringIO())
        historical_options = dict(
            cases=cases_path, persona_report=persona_path, run_directory=historical_dir,
            model="test-reactor", k=[3], checkpoint=None,
        )
        historical.handle(**historical_options, score_only=False)
        assert len(reaction_requests) == 12
        historical.handle(**historical_options, score_only=True)
        assert len(reaction_requests) == 12

    summary = json.loads((historical_dir / "summary-k3.json").read_text(encoding="utf-8"))
    artifact = json.loads((historical_dir / "synthetic-startup-k3.json").read_text(encoding="utf-8"))
    assert summary["latest_cohort_review_date"] == "2020-01-01"
    assert summary["runs"][0]["revised"]["accuracy"] == 1
    _assert_django_storage(summary, artifact)
