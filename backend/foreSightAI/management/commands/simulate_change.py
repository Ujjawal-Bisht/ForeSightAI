"""Run a review-grounded prototype simulation and emit an inspectable JSON result."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from foresightai.config import configuration as config
from foresightai.feature_extraction.llm_client import GeminiClient
from foresightai.simulation.service import SimulationError, run_simulation


class Command(BaseCommand):
    help = "Simulate a proposed change with the personas in a saved experiment report."

    def add_arguments(self, parser):
        parser.add_argument("change", help="Proposed software product change")
        parser.add_argument("--persona-report", type=Path, required=True)
        parser.add_argument("--model", default=config.LLM_MODEL)
        parser.add_argument("--output", type=Path, help="Create a new JSON result file")
        parser.add_argument("--checkpoint", type=Path, help="Reuse validated reactions from this local file")

    def handle(self, *args, **options):
        output = options["output"]
        if output is not None and output.exists():
            raise CommandError("The output path already exists. Choose a new file.")
        try:
            result = run_simulation(
                options["change"], options["persona_report"], options["model"],
                provider_factory=GeminiClient, checkpoint_path=options.get("checkpoint"),
            )
        except SimulationError as exc:
            raise CommandError(str(exc)) from None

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
