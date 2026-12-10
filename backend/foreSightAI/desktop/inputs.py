"""Local file adapters and deterministic cohort selection for desktop projects."""

import csv
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from random import Random
from zipfile import ZipFile

from foresightai.ingestion.preprocessing import generate_review_hash, normalize_review_text, validate_rating

MAX_REVIEWS = 50_000
MAX_REVIEW_BYTES = 100 * 1024 * 1024
MAX_PROPOSAL_BYTES = 25 * 1024 * 1024
MAX_PACKED_BYTES = 200 * 1024 * 1024
MAX_PROPOSAL_SECTIONS = 200
MAX_PROPOSAL_CHARACTERS = 120_000
SAMPLE_SIZE = 200
SAMPLE_SEED = 42


def _check_zip(data: bytes) -> None:
    with ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 5_000 or sum(item.file_size for item in members) > MAX_PACKED_BYTES:
            raise ValueError("The Office file expands past the supported size.")


def _spreadsheet_rows(data: bytes):
    from openpyxl import load_workbook

    _check_zip(data)
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        sheet = next(iter(workbook.worksheets), None)
        if sheet is None:
            raise ValueError("The workbook has no worksheets.")
        rows = sheet.iter_rows(values_only=True)
        headers = [str(value).strip() if value is not None else "" for value in next(rows, ())]
        if not headers or len(set(headers)) != len(headers):
            raise ValueError("Use a single header row with unique column names.")
        yield from (dict(zip(headers, row)) for row in rows if any(value is not None for value in row))
    finally:
        workbook.close()


def review_rows(filename: str, data: bytes):
    suffix = Path(filename).suffix.lower()
    if len(data) > MAX_REVIEW_BYTES:
        raise ValueError("The review file must be no larger than 100 MiB.")
    if suffix == ".xlsx":
        yield from _spreadsheet_rows(data)
        return
    if suffix not in {".csv", ".json", ".jsonl"}:
        raise ValueError("Upload reviews as CSV, XLSX, JSON or JSONL.")

    text = data.decode("utf-8-sig")
    if suffix == ".csv":
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("Use a single header row with unique column names.")
        yield from reader
    elif suffix == ".jsonl":
        for number, line in enumerate(io.StringIO(text), start=1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON at line {number}.") from exc
    else:
        document = json.loads(text)
        if not isinstance(document, list):
            raise ValueError("The JSON review file must contain an array.")
        yield from document


def inspect_reviews(filename: str, data: bytes, text_column: str, rating_column: str):
    rows = enumerate(review_rows(filename, data), start=1)
    imported, seen, errors = [], set(), []
    fields_found = set()
    counts = {"rows": 0, "accepted": 0, "duplicates": 0, "rejected": 0}
    for row_number, row in rows:
        if row_number > MAX_REVIEWS:
            raise ValueError("Import up to 50,000 rows per project.")
        counts["rows"] += 1
        if isinstance(row, dict):
            fields_found.update(row)
        raw_text = row.get(text_column) if isinstance(row, dict) else None
        normalized = normalize_review_text(raw_text) if isinstance(raw_text, str) else ""
        rating = validate_rating(row.get(rating_column)) if isinstance(row, dict) else None
        if not normalized or len(normalized) > 20_000 or rating is None:
            counts["rejected"] += 1
            if len(errors) < 20:
                errors.append(row_number)
            continue

        title = normalize_review_text(row.get("title"))[:300]
        digest = generate_review_hash({
            "asin": row.get("asin", ""), "user_id": row.get("user_id", ""),
            "rating": rating, "title_normalized": title, "text_normalized": normalized,
        })
        if digest in seen:
            counts["duplicates"] += 1
            continue
        seen.add(digest)
        imported.append({
            "source_row": row_number, "rating": rating, "text": normalized, "title": title,
            "fingerprint": digest,
        })
    if counts["rows"] and not {text_column, rating_column} <= fields_found:
        raise ValueError("The selected text or rating column is missing.")
    counts["accepted"] = len(imported)
    return imported, counts, errors


def proposal_sections(filename: str, data: bytes) -> list[dict[str, str]]:
    if len(data) > MAX_PROPOSAL_BYTES:
        raise ValueError("The proposal file must be no larger than 25 MiB.")
    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        from docx import Document

        _check_zip(data)
        document = Document(io.BytesIO(data))
        paragraphs = [(f"Paragraph {number}", paragraph.text)
                      for number, paragraph in enumerate(document.paragraphs, start=1)]
        for number, table in enumerate(document.tables, start=1):
            paragraphs.append((f"Table {number}", "\n".join(
                " | ".join(cell.text for cell in row.cells) for row in table.rows
            )))
    elif suffix == ".pdf":
        from pypdf import PdfReader

        document = PdfReader(io.BytesIO(data), strict=False)
        if document.is_encrypted:
            raise ValueError("Export an unencrypted proposal PDF.")
        if len(document.pages) > MAX_PROPOSAL_SECTIONS:
            raise ValueError("Import up to 200 proposal pages.")
        paragraphs = [(f"Page {number}", page.extract_text() or "")
                      for number, page in enumerate(document.pages, start=1)]
    elif suffix == ".txt":
        text = data.decode("utf-8-sig")
        paragraphs = [(f"Section {number}", paragraph)
                      for number, paragraph in enumerate(re.split(r"\n\s*\n", text), start=1)]
    else:
        raise ValueError("Upload the proposal as DOCX, a text-based PDF or TXT.")

    sections = [{"source": source, "text": text.strip()} for source, text in paragraphs if text.strip()]
    if not sections:
        raise ValueError("No readable text was found. For scanned PDFs, provide a text version.")
    if len(sections) > MAX_PROPOSAL_SECTIONS or sum(len(item["text"]) for item in sections) > MAX_PROPOSAL_CHARACTERS:
        raise ValueError("Use a proposal with no more than 200 sections and 120,000 characters.")
    return sections


def balanced_sample(rows, limit=SAMPLE_SIZE):
    groups = defaultdict(list)
    for row_id, rating in sorted(rows):
        groups[rating].append(row_id)
    generator = Random(SAMPLE_SEED)
    for group in groups.values():
        generator.shuffle(group)

    selected = []
    while groups and len(selected) < limit:
        for rating in sorted(groups):
            group = groups[rating]
            selected.append(group.pop())
            if not group:
                del groups[rating]
            if len(selected) == limit:
                break
    return sorted(selected)
