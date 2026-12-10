"""Django persistence for sourced validation cases and evaluated simulations."""

from uuid import uuid4

from django.conf import settings
from django.db import models


class HistoricalCase(models.Model):
    class Sentiment(models.TextChoices):
        NEGATIVE = "negative", "Negative"
        NEUTRAL = "neutral", "Neutral"
        POSITIVE = "positive", "Positive"

    case_id = models.SlugField(primary_key=True, max_length=100)
    product = models.CharField(max_length=150)
    announcement_date = models.DateField()
    proposal = models.TextField()
    observed_sentiment = models.CharField(max_length=8, choices=Sentiment)
    observed_outcome = models.TextField()
    observation_scope = models.TextField()
    sources = models.JSONField()


class ValidationResult(models.Model):
    simulation_id = models.UUIDField(primary_key=True, editable=False)
    case = models.ForeignKey(HistoricalCase, on_delete=models.PROTECT, related_name="results")
    persona_count = models.PositiveSmallIntegerField()
    reaction_model = models.CharField(max_length=150)
    observed_sentiment = models.CharField(max_length=8, choices=HistoricalCase.Sentiment)
    initial_sentiment = models.CharField(max_length=8, choices=HistoricalCase.Sentiment)
    revised_sentiment = models.CharField(max_length=8, choices=HistoricalCase.Sentiment)
    evidence_level = models.CharField(max_length=8)
    case_snapshot = models.JSONField()
    simulation = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["reaction_model", "persona_count"], name="validation_model_k_idx")]


class SimulationRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    change = models.TextField()
    persona_report = models.TextField()
    reaction_model = models.CharField(max_length=150)
    status = models.CharField(max_length=10, choices=Status, default=Status.QUEUED)
    result = models.JSONField(null=True)
    error_code = models.CharField(max_length=40, blank=True)
    error_message = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=["status", "created_at"], name="simulation_queue_idx")]
