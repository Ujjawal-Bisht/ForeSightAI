"""Project-scoped data and resumable desktop jobs."""

from uuid import uuid4

from django.db import models


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=120)
    review_counts = models.JSONField(default=dict)
    rejected_rows = models.JSONField(default=list)
    proposal_sections = models.JSONField(default=list)
    suggested_changes = models.JSONField(default=list)
    confirmed_changes = models.JSONField(default=list)
    cohort_report = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ImportedReview(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="reviews")
    source_row = models.PositiveIntegerField()
    rating = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=300)
    text = models.TextField()
    fingerprint = models.CharField(max_length=64)
    features = models.JSONField(null=True)
    embedding = models.JSONField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["project", "fingerprint"], name="desktop_project_review_unique")
        ]


class Job(models.Model):
    class Kind(models.TextChoices):
        PROPOSAL = "proposal", "Read proposal"
        SAMPLE = "sample", "Analyze review sample"
        FULL = "full", "Analyze all reviews"
        ASSESS = "assess", "Assess confirmed changes"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        PAUSING = "pausing", "Pausing"
        PAUSED = "paused", "Paused"
        CANCELLING = "cancelling", "Cancelling"
        CANCELLED = "cancelled", "Cancelled"
        FAILED = "failed", "Failed"
        DONE = "done", "Complete"

    IN_FLIGHT = (Status.RUNNING, Status.PAUSING, Status.CANCELLING)
    OPEN = (Status.QUEUED, *IN_FLIGHT, Status.PAUSED)

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="jobs")
    kind = models.CharField(max_length=10, choices=Kind)
    status = models.CharField(max_length=10, choices=Status, default=Status.QUEUED)
    progress = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=240, blank=True)
    changes = models.JSONField(default=list)
    cohort = models.JSONField(null=True)
    result = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project"],
                condition=models.Q(status__in=["queued", "running", "pausing", "cancelling", "paused"]),
                name="desktop_project_one_active_job",
            )
        ]
        indexes = [models.Index(fields=["status", "id"], name="desktop_job_queue_idx")]
