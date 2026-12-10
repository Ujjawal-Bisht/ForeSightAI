"""Django persistence for sourced validation cases and evaluated simulations."""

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
