"""Store historical evaluation results atomically and deduplicate by simulation ID."""

from django.db import transaction

from .models import HistoricalCase, ValidationResult


@transaction.atomic
def persist_historical_evaluation(cases: list[dict], scores: list[dict], artifacts: list[dict]) -> int:
    snapshots = {case["case_id"]: case for case in cases}
    case_rows = {}
    for case_id, snapshot in snapshots.items():
        case_rows[case_id], _ = HistoricalCase.objects.update_or_create(
            case_id=case_id, defaults={key: value for key, value in snapshot.items() if key != "case_id"}
        )

    simulations = {artifact["simulation"]["simulation_id"]: artifact["simulation"] for artifact in artifacts}
    inserted = 0
    for run in scores:
        for score in run["cases"]:
            simulation_id = score["simulation_id"]
            simulation = simulations[simulation_id]
            case_id = score["case_id"]
            _, created = ValidationResult.objects.get_or_create(
                simulation_id=simulation_id,
                defaults={
                    "case": case_rows[case_id],
                    "persona_count": run["k"],
                    "reaction_model": simulation["reaction_model"],
                    "observed_sentiment": score["observed"],
                    "initial_sentiment": score["initial"],
                    "revised_sentiment": score["revised"],
                    "evidence_level": score["coverage"],
                    "case_snapshot": snapshots[case_id],
                    "simulation": simulation,
                },
            )
            inserted += int(created)
    return inserted
