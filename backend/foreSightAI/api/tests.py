"""Test API ownership, worker lifecycle, and the real HTTP request path."""

import json
from contextlib import nullcontext
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import LiveServerTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from foresightai.personas.report import load_persona_report

from ..models import SimulationRun
from ..simulation_jobs import process_next_simulation


CHANGE = "Reduce application startup time from eight seconds to three."
PILOT_REPORT = settings.BASE_DIR.parent / "reports/persona_pilot_v1-222ee4318a1e9a158ba591a8d4e20131.json"


@override_settings(SIMULATION_PERSONA_REPORT=PILOT_REPORT)
class SimulationAPITests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="owner")
        self.other_user = get_user_model().objects.create_user(username="other")
        self.client = APIClient()
        self.submit_url = reverse("simulation-submit")

    def _submit(self, url=None):
        self.client.force_authenticate(self.owner)
        response = self.client.post(url or self.submit_url, {"change": CHANGE}, format="json")
        self.assertEqual(response.status_code, 202)
        return response

    def test_submission_requires_auth_and_valid_change_string(self):
        response = self.client.post(self.submit_url, {"change": CHANGE}, format="json")
        self.assertEqual(response.status_code, 401)
        self.client.force_authenticate(self.owner)
        for value in ("   ", "a" * 2001, 42, ["change"]):
            with self.subTest(value=value):
                response = self.client.post(self.submit_url, {"change": value}, format="json")
                self.assertEqual(response.status_code, 400)
        self.assertFalse(SimulationRun.objects.exists())

    def test_legacy_route_and_owner_visibility(self):
        response = self._submit(reverse("simulate"))
        payload = response.json()
        run = SimulationRun.objects.get()
        self.assertEqual(run.owner, self.owner)
        self.assertEqual(payload["status"], "queued")
        self.assertIsNone(payload["result"])
        self.assertIsNone(payload["error"])
        detail = reverse("simulation-detail", kwargs={"run_id": run.pk})
        self.assertTrue(response["Location"].endswith(detail))

        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(detail).status_code, 401)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(detail).json()["status"], "queued")

    def test_missing_personas_returns_503_without_creating_a_job(self):
        with TemporaryDirectory() as directory, override_settings(
            SIMULATION_PERSONA_REPORT=Path(directory) / "missing.json"
        ):
            self.client.force_authenticate(self.owner)
            response = self.client.post(self.submit_url, {"change": CHANGE}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "personas_unavailable")
        self.assertFalse(SimulationRun.objects.exists())

    def test_expired_job_is_failed_and_cannot_replace_the_error_with_a_late_result(self):
        expired_id = self._submit().json()["id"]

        def finish_after_expiry(*args):
            SimulationRun.objects.filter(pk=expired_id).update(started_at=timezone.now() - timedelta(hours=2))
            self.assertFalse(process_next_simulation())
            return {"late": True}

        with patch("foreSightAI.simulation_jobs.run_simulation", side_effect=finish_after_expiry):
            self.assertTrue(process_next_simulation())
        expired = SimulationRun.objects.get(pk=expired_id)
        self.assertEqual(expired.status, SimulationRun.Status.FAILED)
        self.assertEqual(expired.error_code, "worker_timeout")
        self.assertIsNotNone(expired.finished_at)
        self.assertIsNone(expired.result)


@override_settings(SIMULATION_PERSONA_REPORT=PILOT_REPORT)
class SimulationHTTPTests(LiveServerTestCase):
    def test_token_auth_http_submission_worker_result_and_provider_timeout(self):
        owner = get_user_model().objects.create_user(username="http-owner")
        token = Token.objects.create(user=owner)
        report = load_persona_report(Path(settings.SIMULATION_PERSONA_REPORT))
        rows = [
            SimpleNamespace(review_id=review_id, extracted_features={
                "overall_sentiment": "negative",
                "aspects": [{"aspect": "startup time", "sentiment": "negative"}],
                "pain_points": [], "preferences": [], "feature_requests": [], "behavioral_signals": [],
            })
            for review_id in report.review_ids
        ]
        prompts = []

        def generate(prompt):
            context = json.loads(prompt.split("\nContext:\n", 1)[1])
            if not prompts:
                self.assertEqual(request(detail)[2]["status"], "running")
            prompts.append(context)
            revised = context["initial_reaction"] is not None
            return json.dumps({
                "stance": "accept",
                "strength": 4 if revised else 3,
                "reasoning": "Faster startup would reduce waiting.",
                "benefits": ["Shorter wait"],
                "concerns": ["Validate on older hardware."],
                "evidence_review_ids": [context["historical_aspect_signals"][0]["review_id"]],
                "revision_reason": "Peer reactions reinforced the expected benefit." if revised else None,
            })

        connection = SimpleNamespace(execute=lambda query: SimpleNamespace(all=lambda: rows))
        engine = SimpleNamespace(connect=lambda: nullcontext(connection))

        def request(path, body=None):
            request = Request(
                self.live_server_url + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Authorization": f"Token {token.key}", "Content-Type": "application/json"},
            )
            with urlopen(request, timeout=10) as response:
                return response.status, response.headers, json.load(response)

        with (
            patch("foresightai.simulation.service.config.GOOGLE_API_KEY", "test-only"),
            patch.dict("sys.modules", {"foresightai.database.connection": SimpleNamespace(engine=engine)}),
            patch("foresightai.simulation.service.GeminiClient", return_value=SimpleNamespace(generate=generate)) as provider,
        ):
            response_status, headers, queued = request(reverse("simulation-submit"), {"change": CHANGE})
            self.assertEqual(response_status, 202)
            self.assertEqual(queued["status"], "queued")
            provider.assert_not_called()
            detail = reverse("simulation-detail", kwargs={"run_id": queued["id"]})
            self.assertEqual(headers["Location"], self.live_server_url + detail)
            self.assertEqual(request(detail)[2]["status"], "queued")

            call_command("run_simulation_worker", once=True, stdout=StringIO())
            response_status, _, finished = request(detail)
            self.assertEqual(response_status, 200)
            self.assertEqual(finished["status"], "succeeded")
            self.assertEqual(finished["id"], finished["result"]["simulation_id"])
            self.assertIsNotNone(finished["started_at"])
            self.assertIsNotNone(finished["finished_at"])
            self.assertEqual(finished["result"]["historical_evidence"]["cohort_size"], len(report.review_ids))
            self.assertEqual(finished["result"]["recommendation"]["decision"], "Ship")
            self.assertEqual(len(prompts), 6)

            def timeout(prompt):
                raise TimeoutError("private provider detail")

            provider.return_value = SimpleNamespace(generate=timeout)
            _, _, second = request(reverse("simulation-submit"), {"change": CHANGE})
            call_command("run_simulation_worker", once=True, stdout=StringIO())
            failed_path = reverse("simulation-detail", kwargs={"run_id": second["id"]})
            _, _, failed = request(failed_path)
            self.assertEqual(failed["status"], "failed")
            self.assertEqual(failed["error"]["code"], "provider_timeout")
            self.assertNotIn("private provider detail", json.dumps(failed))
            self.assertIsNone(failed["result"])
