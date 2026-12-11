"""Single-user desktop screens backed by isolated local projects."""

from hmac import compare_digest
from threading import Lock
from zipfile import BadZipFile

from django.conf import settings
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from .inputs import MAX_PROPOSAL_BYTES, MAX_REVIEW_BYTES, inspect_reviews, proposal_sections
from .models import ImportedReview, Job, Project


class DesktopBoundary:
    def __init__(self, get_response):
        self.get_response = get_response
        self.launch_lock = Lock()
        self.launched = False

    def __call__(self, request):
        if request.META.get("REMOTE_ADDR") != "127.0.0.1":
            return HttpResponseForbidden("Desktop access is local only.")
        if request.path == "/launch/":
            token = request.headers.get("X-ForeSight-Launch", "")
            with self.launch_lock:
                if request.method != "GET" or self.launched or not compare_digest(
                    token.encode("utf-8"), settings.DESKTOP_LAUNCH_TOKEN.encode("utf-8")
                ):
                    return HttpResponseForbidden("Open ForeSightAI from the desktop launcher.")
                self.launched = True
                request.session.cycle_key()
                request.session["desktop"] = True
                response = redirect("desktop-home")
        elif request.session.get("desktop"):
            response = self.get_response(request)
        else:
            return HttpResponseForbidden("Open ForeSightAI from the desktop launcher.")
        response["Cache-Control"] = "no-store"
        # Chromium sends Origin: null for form navigations under no-referrer.
        response["Referrer-Policy"] = "same-origin"
        response["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response


def _home(request, error=None):
    return render(request, "desktop/home.html", {"projects": Project.objects.order_by("-created_at"), "error": error})


@require_safe
def home(request):
    return _home(request)


@require_POST
def create_project(request):
    from docx.opc.exceptions import PackageNotFoundError
    from lxml.etree import XMLSyntaxError
    from openpyxl.utils.exceptions import InvalidFileException
    from pypdf.errors import PyPdfError

    name = request.POST.get("name", "").strip()
    review_file = request.FILES.get("reviews")
    proposal_file = request.FILES.get("proposal")
    if not 1 <= len(name) <= 120 or not review_file or not proposal_file:
        return _home(request, "Enter a project name and select both files.")
    if review_file.size > MAX_REVIEW_BYTES or proposal_file.size > MAX_PROPOSAL_BYTES:
        return _home(request, "Use a review file up to 100 MiB and proposal up to 25 MiB.")
    text_column = request.POST.get("text_column", "text").strip()
    rating_column = request.POST.get("rating_column", "rating").strip()
    if not text_column or not rating_column or text_column == rating_column:
        return _home(request, "Choose two distinct column names for review text and rating.")

    try:
        reviews, counts, rejected_rows = inspect_reviews(
            review_file.name, review_file.read(), text_column, rating_column
        )
        sections = proposal_sections(proposal_file.name, proposal_file.read())
    except (BadZipFile, OSError, PackageNotFoundError, PyPdfError, XMLSyntaxError, InvalidFileException):
        return _home(request, "The uploaded file could not be read. Check its format and try again.")
    except (UnicodeError, ValueError) as exc:
        return _home(request, str(exc))

    if counts["accepted"] < 4:
        return _home(request, f"Accepted {counts['accepted']} reviews. At least four valid reviews are required.")
    with transaction.atomic():
        project = Project.objects.create(
            name=name, review_counts=counts, rejected_rows=rejected_rows, proposal_sections=sections
        )
        ImportedReview.objects.bulk_create(
            (ImportedReview(project=project, **review) for review in reviews), batch_size=1_000
        )
        Job.objects.create(project=project, kind=Job.Kind.PROPOSAL)
    return redirect("desktop-project", project_id=project.pk)


def _project(request, project, error=None):
    jobs = project.jobs.order_by("-id")
    active = jobs.filter(status__in=Job.OPEN).first()
    changes = project.confirmed_changes or project.suggested_changes
    return render(request, "desktop/project.html", {
        "project": project, "jobs": jobs, "active": active, "error": error,
        "refresh": active is not None and active.status != Job.Status.PAUSED and error is None,
        "can_delete": active is None or active.status not in Job.IN_FLIGHT,
        "changes": changes, "extra_rows": range(max(0, 20 - len(changes))),
        "cohort_size": len(project.cohort_report["review_ids"]) if project.cohort_report else 0,
    })


@require_safe
def project_detail(request, project_id):
    return _project(request, get_object_or_404(Project, pk=project_id))


@require_POST
@transaction.atomic
def project_action(request, project_id):
    project = get_object_or_404(Project.objects.select_for_update(), pk=project_id)
    action = request.POST.get("action")
    if action == "delete":
        if request.POST.get("confirm_delete") != "yes":
            return _project(request, project, "Confirm that you want to delete this project and its reports.")
        active = project.jobs.select_for_update().filter(status__in=Job.OPEN).first()
        if active is not None and active.status in Job.IN_FLIGHT:
            return _project(request, project, "Cancel or pause the running process before deleting this project.")
        project.delete()
        return redirect("desktop-home")

    if action in {"pause", "cancel", "resume"}:
        return _control_job(request, project, action)
    if project.jobs.filter(status__in=Job.OPEN).exists():
        return _project(request, project, "Finish or cancel the current process before starting another.")

    if action in {Job.Kind.PROPOSAL, Job.Kind.SAMPLE, Job.Kind.FULL}:
        Job.objects.create(project=project, kind=action)
    elif action in {"save", Job.Kind.ASSESS}:
        descriptions = request.POST.getlist("description")
        sources = request.POST.getlist("source")
        if len(descriptions) != len(sources) or len(descriptions) > 20:
            return _project(request, project, "Confirm up to 20 proposed changes.")
        valid_sources = {section["source"] for section in project.proposal_sections}
        changes = []
        for description, source in zip(descriptions, sources, strict=True):
            description = description.strip()
            if len(description) > 2_000:
                return _project(request, project, "Each proposed change must be at most 2,000 characters.")
            if description:
                changes.append({"description": description, "source": source if source in valid_sources else "Manual"})
        if not changes:
            return _project(request, project, "Confirm at least one proposed change.")
        project.confirmed_changes = changes
        project.save(update_fields=["confirmed_changes"])
        if action == Job.Kind.ASSESS:
            if not project.cohort_report:
                return _project(request, project, "Analyze the reviews before starting an assessment.")
            Job.objects.create(project=project, kind=Job.Kind.ASSESS, changes=changes, cohort=project.cohort_report)
    else:
        return _project(request, project, "Choose a valid project action.")
    return redirect("desktop-project", project_id=project.id)


def _control_job(request, project, action):
    try:
        job_id = int(request.POST.get("job_id", ""))
    except ValueError:
        return _project(request, project, "Choose a process to control.")
    job = get_object_or_404(project.jobs.select_for_update(), pk=job_id)
    transitions = {
        "pause": {Job.Status.QUEUED: Job.Status.PAUSED, Job.Status.RUNNING: Job.Status.PAUSING},
        "cancel": {
            Job.Status.QUEUED: Job.Status.CANCELLED,
            Job.Status.PAUSED: Job.Status.CANCELLED,
            Job.Status.RUNNING: Job.Status.CANCELLING,
            Job.Status.PAUSING: Job.Status.CANCELLING,
        },
        "resume": {Job.Status.PAUSED: Job.Status.QUEUED, Job.Status.FAILED: Job.Status.QUEUED},
    }
    status = transitions[action].get(job.status)
    if status is None:
        return _project(request, project, "This process has already changed. Check its current status.")
    if action == "resume" and project.jobs.exclude(pk=job.pk).filter(status__in=Job.OPEN).exists():
        return _project(request, project, "Finish or cancel the current process before resuming another.")
    updates = {"status": status, "error": ""}
    if status == Job.Status.CANCELLED:
        updates["result"] = None
    Job.objects.filter(pk=job.pk).update(**updates)
    return redirect("desktop-project", project_id=project.pk)


@require_safe
def report_detail(request, project_id, job_id):
    job = get_object_or_404(
        Job.objects.select_related("project"), pk=job_id, project_id=project_id,
        kind=Job.Kind.ASSESS, status=Job.Status.DONE,
    )
    response = render(request, "desktop/report.html", {"job": job, "report": job.result})
    if request.GET.get("export") == "html":
        response["Content-Disposition"] = f'attachment; filename="foresight-assessment-{job.pk}.html"'
    return response
