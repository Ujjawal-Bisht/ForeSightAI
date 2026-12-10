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
