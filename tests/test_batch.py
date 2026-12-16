import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from claimguard.batch import generate_pdf_samples, ingest_pdf_folder
from claimguard.toolkit import parse_pdf
from claimguard.webapp import create_app


def test_sample_pdfs_and_recursive_batch_ingestion(tmp_path):
    entries = generate_pdf_samples(tmp_path / "samples", 6)
    assert len(entries) == 30
    assert all((tmp_path / "samples" / e["file"]).is_file() for e in entries)
    sample = parse_pdf(tmp_path / "samples" / entries[0]["file"])
    assert sample.page_count == 1
    assert "合成演示" in sample.pages[0]["text"]
    report = ingest_pdf_folder(tmp_path / "samples", tmp_path / "out", recursive=True)
    assert report["total"] == 30
    assert report["succeeded"] == 30
    assert report["failed"] == 0
    assert report["requires_field_confirmation"] is True
    assert (tmp_path / "out" / "batch-report.json").is_file()


def test_batch_failure_is_reported_not_hidden(tmp_path):
    (tmp_path / "bad.pdf").write_text("not a pdf")
    report = ingest_pdf_folder(tmp_path, tmp_path / "out")
    assert report["failed"] == 1
    assert report["records"][0]["status"] == "failed"


def test_batch_folder_api_and_upload(tmp_path):
    client = TestClient(create_app(tmp_path / "web"))
    samples = tmp_path / "samples"
    entries = generate_pdf_samples(samples, 1)
    response = client.post("/api/batches/pdf-folder", json={"path": str(samples), "recursive": True})
    assert response.status_code == 200
    assert response.json()["succeeded"] == 5
    file = tmp_path / "upload.pdf"
    file.write_bytes((samples / entries[0]["file"]).read_bytes())
    with file.open("rb") as handle:
        response = client.post("/api/batches/pdf-upload", files=[("files", ("sample.pdf", handle, "application/pdf"))])
    assert response.status_code == 200
    assert response.json()["succeeded"] == 1
