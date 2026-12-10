"""Request and response schemas for the simulation API."""

from rest_framework import serializers

from ..models import SimulationRun


class ChangeField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class SimulationSubmissionSerializer(serializers.Serializer):
    change = ChangeField(max_length=2000, trim_whitespace=True)


class SimulationRunSerializer(serializers.ModelSerializer):
    error = serializers.SerializerMethodField()

    class Meta:
        model = SimulationRun
        fields = (
            "id", "change", "status", "created_at", "started_at", "finished_at", "result", "error"
        )
        read_only_fields = fields

    def get_error(self, run):
        if not run.error_code:
            return None
        return {"code": run.error_code, "message": run.error_message}
