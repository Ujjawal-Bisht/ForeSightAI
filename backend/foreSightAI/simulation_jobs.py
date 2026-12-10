"""Claim and run persisted simulation jobs outside the HTTP request."""

import logging
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from foresightai.simulation.service import SimulationError, run_simulation

from .models import SimulationRun

logger = logging.getLogger(__name__)


@transaction.atomic
def _claim_next_simulation() -> SimulationRun | None:
    run = (
        SimulationRun.objects.select_for_update(skip_locked=True)
        .filter(status=SimulationRun.Status.QUEUED)
        .order_by("created_at", "id")
        .first()
    )
    if run is not None:
        run.status = SimulationRun.Status.RUNNING
        run.started_at = timezone.now()
        run.save(update_fields=["status", "started_at"])
    return run


def process_next_simulation() -> bool:
    now = timezone.now()
    cutoff = now - timedelta(seconds=settings.SIMULATION_MAX_RUN_SECONDS)
    SimulationRun.objects.filter(
        status=SimulationRun.Status.RUNNING, started_at__lt=cutoff
    ).update(
        status=SimulationRun.Status.FAILED,
        error_code="worker_timeout",
        error_message="The simulation did not finish within the worker time limit.",
        finished_at=now,
    )
    run = _claim_next_simulation()
    if run is None:
        return False

    try:
        result = run_simulation(run.change, Path(run.persona_report), run.reaction_model)
        result["simulation_id"] = str(run.pk)
        outcome = {"status": SimulationRun.Status.SUCCEEDED, "result": result}
    except SimulationError as exc:
        outcome = {
            "status": SimulationRun.Status.FAILED,
            "error_code": exc.code,
            "error_message": str(exc),
        }
    except Exception as exc:
        logger.error("Simulation %s failed with %s", run.pk, type(exc).__name__)
        outcome = {
            "status": SimulationRun.Status.FAILED,
            "error_code": "internal_error",
            "error_message": "The simulation could not be completed.",
        }

    SimulationRun.objects.filter(pk=run.pk, status=SimulationRun.Status.RUNNING).update(
        finished_at=timezone.now(), **outcome
    )
    return True
