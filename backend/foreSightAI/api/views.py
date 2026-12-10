"""Authenticated endpoints for submitting and retrieving simulation jobs."""

from pathlib import Path

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import SimulationRun
from .serializers import SimulationRunSerializer, SimulationSubmissionSerializer


class SimulationAPIView(APIView):
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)
    parser_classes = (JSONParser,)
    renderer_classes = (JSONRenderer,)


class SimulationSubmitView(SimulationAPIView):
    def post(self, request):
        submission = SimulationSubmissionSerializer(data=request.data)
        submission.is_valid(raise_exception=True)
        report_path = Path(settings.SIMULATION_PERSONA_REPORT).resolve()
        if not report_path.is_file():
            return Response(
                {"error": {"code": "personas_unavailable", "message": "No persona configuration is available."}},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        run = SimulationRun.objects.create(
            owner=request.user,
            change=submission.validated_data["change"],
            persona_report=str(report_path),
            reaction_model=settings.SIMULATION_MODEL,
        )
        status_url = request.build_absolute_uri(reverse("simulation-detail", kwargs={"run_id": run.pk}))
        return Response(
            SimulationRunSerializer(run).data,
            status=status.HTTP_202_ACCEPTED,
            headers={"Location": status_url},
        )


class SimulationDetailView(SimulationAPIView):
    def get(self, request, run_id):
        run = get_object_or_404(SimulationRun, pk=run_id, owner=request.user)
        return Response(SimulationRunSerializer(run).data)
