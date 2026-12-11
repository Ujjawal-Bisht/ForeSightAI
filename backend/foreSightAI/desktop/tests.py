"""Exercise the offline desktop workflow without cloud credentials or model downloads."""

import io
import json
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from docx import Document
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from foresightai.feature_extraction.schema import ReviewFeatureExtraction

from .inputs import balanced_sample, inspect_reviews, proposal_sections
from .jobs import process_next
from .models import ImportedReview, Job, Project


class StubModel:
    def generate(self, prompt):
        if prompt.startswith("Extract distinct"):
            return json.dumps({"changes": [
                {"description": "Reduce application startup time.", "source": "Paragraph 1"},
                {"description": "Improve crash recovery.", "source": "Paragraph 2"},
            ]})
        if prompt.startswith("Simulate"):
            context = json.loads(prompt.split("\nContext:\n", 1)[1])
            return json.dumps({
                "stance": "accept", "strength": 4, "reasoning": "Potential benefit in this cohort.",
                "benefits": ["Less waiting"], "concerns": [],
                "evidence_review_ids": [item["review_id"] for item in context["historical_aspect_signals"][:1]],
                "revision_reason": "Peer reactions supported the change." if context["initial_reaction"] else None,
            })
        marker = next(f"fixture-{name}" for name in ("startup", "reliability", "pricing") if f"fixture-{name}" in prompt)
        aspects = {"fixture-startup": "startup time", "fixture-reliability": "reliability", "fixture-pricing": "pricing"}
        return ReviewFeatureExtraction(
            overall_sentiment="positive", aspects=[{"aspect": aspects[marker], "sentiment": "positive"}],
            pain_points=[], preferences=[], feature_requests=[], behavioral_signals=[],
        ).model_dump_json()


def stub_embed(texts):
    values = np.zeros((len(texts), 384))
    for index, text in enumerate(texts):
        aspect = next(i for i, term in enumerate(("startup time", "reliability", "pricing")) if term in text)
        values[index, aspect] = 1
    return values


class OfflineDesktopTests(TestCase):
    def test_import_requires_same_origin_and_session_csrf_token(self):
        host = "127.0.0.1:8765"
        origin = f"http://{host}"
        client = Client(enforce_csrf_checks=True, HTTP_HOST=host)
        client.get("/launch/", headers={"X-ForeSight-Launch": settings.DESKTOP_LAUNCH_TOKEN})
        page = client.get("/")
        self.assertEqual(page.headers["Referrer-Policy"], "same-origin")
        csrf_token = str(page.context["csrf_token"])

        def submit(request_origin, token):
            return client.post("/projects/new/", {
                "name": "Release review",
                "reviews": SimpleUploadedFile("reviews.csv", b"text,rating\nFast startup,5\nSlow launch,2\nStable app,4\nHelpful menus,3\n"),
                "proposal": SimpleUploadedFile("proposal.txt", b"Reduce startup time."),
                "csrfmiddlewaretoken": token,
            }, headers={"Origin": request_origin})

        self.assertEqual(submit("null", csrf_token).status_code, 403)
        self.assertEqual(submit("http://127.0.0.1:8766", csrf_token).status_code, 403)
        self.assertEqual(submit(origin, "").status_code, 403)
        self.assertFalse(Project.objects.exists())
        response = submit(origin, csrf_token)
        self.assertEqual(response.status_code, 302, response.context["error"] if response.context else None)
        project = Project.objects.get()
        self.assertRedirects(response, f"/projects/{project.pk}/", fetch_redirect_response=False)
        self.assertEqual(project.review_counts["accepted"], 4)

    def test_projects_keep_review_data_and_assessments_local(self):
        client = Client(HTTP_HOST="127.0.0.1")
        self.assertEqual(client.get("/").status_code, 403)
        self.assertEqual(client.get("/launch/", headers={"X-ForeSight-Launch": settings.DESKTOP_LAUNCH_TOKEN}).status_code, 302)
        self.assertEqual(client.get("/launch/", headers={"X-ForeSight-Launch": settings.DESKTOP_LAUNCH_TOKEN}).status_code, 403)
        self.assertEqual(client.get("/", REMOTE_ADDR="192.168.1.2").status_code, 403)

        document = Document()
        document.add_paragraph("Reduce application startup time.")
        document.add_paragraph("Improve crash recovery.")
        proposal = io.BytesIO()
        document.save(proposal)
        rows = "text,rating\n" + "\n".join(
            f"Review fixture-{group} {index},5"
            for group in ("startup", "reliability", "pricing") for index in range(4)
        ) + "\nReview fixture-pricing 0,5\n,9\n"
        response = client.post("/projects/new/", {
            "name": "Release review",
            "reviews": SimpleUploadedFile("reviews.csv", rows.encode()),
            "proposal": SimpleUploadedFile("proposal.docx", proposal.getvalue()),
        })
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get()
        self.assertEqual(project.review_counts, {"rows": 14, "accepted": 12, "duplicates": 1, "rejected": 1})
        peer = Project.objects.create(name="Separate project")
        ImportedReview.objects.create(project=peer, source_row=1, rating=1, text="Unrelated.", title="", fingerprint="unrelated")
        worker = lambda: process_next(lambda: nullcontext(StubModel()), lambda: SimpleNamespace(embed_batch=stub_embed))
        self.assertTrue(worker())
        project.refresh_from_db()
        self.assertEqual(len(project.suggested_changes), 2)
        actions = f"/projects/{project.pk}/actions/"
        client.post(actions, {"action": "sample"})
        self.assertTrue(worker())
        project.refresh_from_db()
        self.assertEqual(len(project.cohort_report["review_ids"]), 12)
        self.assertNotIn(peer.reviews.get().id, project.cohort_report["review_ids"])
        client.post(actions, {
            "action": "assess",
            "description": ["Reduce application startup time.", "Improve crash recovery."],
            "source": ["Paragraph 1", "Paragraph 2"],
        })
        self.assertTrue(worker())
        job = project.jobs.get(kind=Job.Kind.ASSESS)
        self.assertEqual(job.status, Job.Status.DONE, job.error)
        self.assertEqual(job.result["release_decision"], "Revise")
        self.assertEqual([item["proposal_source"] for item in job.result["changes"]], ["Paragraph 1", "Paragraph 2"])
        self.assertEqual(job.result["changes"][0]["historical_evidence"]["direct_review_count"], 4)
        self.assertTrue(job.result["changes"][0]["review_excerpts"])
        response = client.get(f"/projects/{project.pk}/reports/{job.id}/?export=html")
        self.assertContains(response, "Reduce application startup time.")
        self.assertIn("attachment;", response.headers["Content-Disposition"])
        self.assertEqual(client.get(f"/projects/{peer.pk}/reports/{job.id}/").status_code, 404)
        client.post(actions, {"action": "delete", "confirm_delete": "yes"})
        self.assertFalse(Project.objects.filter(pk=project.pk).exists())
        self.assertTrue(Project.objects.filter(pk=peer.pk).exists())

    def test_pause_resumes_at_proposal_checkpoint_and_delete_is_confirmed(self):
        client = Client(HTTP_HOST="127.0.0.1")
        client.get("/launch/", headers={"X-ForeSight-Launch": settings.DESKTOP_LAUNCH_TOKEN})
        project = Project.objects.create(name="Release", proposal_sections=[
            {"source": f"Paragraph {number}", "text": f"Change {number}"}
            for number in range(1, 4)
        ])
        peer = Project.objects.create(name="Other release")
        job = project.jobs.create(kind=Job.Kind.PROPOSAL)
        actions = f"/projects/{project.pk}/actions/"

        def control(action):
            return client.post(actions, {"action": action, "job_id": job.pk})

        self.assertEqual(control("pause").status_code, 302)
        self.assertFalse(process_next())
        self.assertEqual(control("resume").status_code, 302)

        def first_batch(prompt):
            locked = client.post(actions, {"action": "delete", "confirm_delete": "yes"})
            self.assertContains(locked, "before deleting this project")
            self.assertEqual(control("pause").status_code, 302)
            return StubModel().generate(prompt)

        self.assertTrue(process_next(lambda: nullcontext(SimpleNamespace(generate=first_batch))))
        job.refresh_from_db()
        self.assertEqual((job.status, job.progress, job.total), (Job.Status.PAUSED, 1, 2))
        page = client.get(f"/projects/{project.pk}/")
        self.assertContains(page, 'value="resume"')
        self.assertContains(page, 'value="cancel"')
        self.assertContains(page, 'value="delete"')
        self.assertNotContains(page, 'http-equiv="refresh"')
        self.assertContains(control("sample"), "before starting another")
        self.assertEqual(control("resume").status_code, 302)

        def last_batch(prompt):
            self.assertIn('"source": "Paragraph 3"', prompt)
            self.assertNotIn('"source": "Paragraph 1"', prompt)
            return '{"changes": []}'

        self.assertTrue(process_next(lambda: nullcontext(SimpleNamespace(generate=last_batch))))
        job.refresh_from_db()
        project.refresh_from_db()
        self.assertEqual(job.status, Job.Status.DONE)
        self.assertEqual(len(project.suggested_changes), 2)
        self.assertContains(client.post(actions, {"action": "delete"}), "Confirm that you want to delete")
        self.assertTrue(Project.objects.filter(pk=project.pk).exists())
        self.assertRedirects(client.post(actions, {"action": "delete", "confirm_delete": "yes"}), "/")
        self.assertFalse(Job.objects.filter(pk=job.pk).exists())
        self.assertTrue(Project.objects.filter(pk=peer.pk).exists())

    def test_cancel_running_job_discards_unpublished_output(self):
        client = Client(HTTP_HOST="127.0.0.1")
        client.get("/launch/", headers={"X-ForeSight-Launch": settings.DESKTOP_LAUNCH_TOKEN})
        project = Project.objects.create(name="Release", proposal_sections=[
            {"source": "Paragraph 1", "text": "Reduce startup time."},
            {"source": "Paragraph 2", "text": "Improve crash recovery."},
        ])
        job = project.jobs.create(kind=Job.Kind.PROPOSAL)
        actions = f"/projects/{project.pk}/actions/"

        def generate(prompt):
            self.assertEqual(client.post(actions, {"action": "cancel", "job_id": job.pk}).status_code, 302)
            job.refresh_from_db()
            self.assertEqual(job.status, Job.Status.CANCELLING)
            return StubModel().generate(prompt)

        self.assertTrue(process_next(lambda: nullcontext(SimpleNamespace(generate=generate))))
        job.refresh_from_db()
        project.refresh_from_db()
        self.assertEqual(job.status, Job.Status.CANCELLED)
        self.assertIsNone(job.result)
        self.assertEqual(project.suggested_changes, [])
        self.assertContains(client.post(actions, {"action": "resume", "job_id": job.pk}), "already changed")
        self.assertEqual(client.post(actions, {"action": "proposal"}).status_code, 302)
        replacement = project.jobs.get(status=Job.Status.QUEUED)
        self.assertEqual(client.post(actions, {"action": "cancel", "job_id": replacement.pk}).status_code, 302)
        self.assertFalse(process_next())

    def test_excel_mapping_and_pdf_without_text(self):
        output = io.BytesIO()
        workbook = Workbook()
        workbook.active.append(["Comment", "Stars"])
        workbook.active.append(["Fast startup", 5])
        workbook.save(output)
        rows, counts, _ = inspect_reviews("reviews.xlsx", output.getvalue(), "Comment", "Stars")
        self.assertEqual(rows[0]["text"], "Fast startup")
        self.assertEqual(counts["accepted"], 1)

        output = io.BytesIO()
        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        pdf.write(output)
        with self.assertRaisesMessage(ValueError, "No readable text"):
            proposal_sections("scan.pdf", output.getvalue())

        output = io.BytesIO()
        pdf = PdfWriter()
        page = pdf.add_blank_page(300, 200)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({
                NameObject("/F1"): DictionaryObject({
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                })
            })
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 30 100 Td (Reduce startup time.) Tj ET")
        page[NameObject("/Contents")] = stream
        pdf.write(output)
        self.assertEqual(proposal_sections("proposal.pdf", output.getvalue()), [
            {"source": "Page 1", "text": "Reduce startup time."}
        ])

    def test_sample_is_reproducible_and_balanced(self):
        rows = [(n, 1 if n < 30 else 5) for n in range(100)]
        first = balanced_sample(rows, limit=10)
        self.assertEqual(first, balanced_sample(list(reversed(rows)), limit=10))
        self.assertEqual(sum(n < 30 for n in first), 5)
