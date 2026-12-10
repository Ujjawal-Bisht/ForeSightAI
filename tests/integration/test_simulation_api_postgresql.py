"""Verify the API and queue claim against isolated real PostgreSQL tables."""

from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_simulation_api_and_worker_on_postgresql():
    script = """
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from foreSightAI.models import SimulationRun
from foreSightAI.simulation_jobs import process_next_simulation

with transaction.atomic():
    with connection.cursor() as cursor:
        for model in (get_user_model(), Token, SimulationRun):
            table = connection.ops.quote_name(model._meta.db_table)
            cursor.execute(
                f'CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP'
            )

    owner = get_user_model().objects.create_user(username='postgres-api-test')
    token = Token.objects.create(user=owner)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION='Token ' + token.key)
    with patch('django.conf.settings.ALLOWED_HOSTS', ['testserver']):
        response = client.post(reverse('simulation-submit'), {'change': 'Reduce startup time.'}, format='json')
        assert response.status_code == 202
        run_id = response.json()['id']
        detail_url = reverse('simulation-detail', kwargs={'run_id': run_id})

        def run_simulation(*args):
            assert SimulationRun.objects.get(pk=run_id).status == SimulationRun.Status.RUNNING
            return {'recommendation': {'decision': 'Revise'}}

        with patch('foreSightAI.simulation_jobs.run_simulation', side_effect=run_simulation) as provider:
            assert process_next_simulation()
            assert not process_next_simulation()
            provider.assert_called_once()

        payload = client.get(detail_url).json()
        assert payload['status'] == 'succeeded'
        assert payload['result']['simulation_id'] == run_id
        assert payload['result']['recommendation']['decision'] == 'Revise'
"""
    completed = subprocess.run(
        [sys.executable, "-B", "backend/manage.py", "shell", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
