"""Tests for document text extraction, classification, and date parsing."""

from __future__ import annotations

from pathlib import Path

from engine.classifier import classify_document, extract_document_date
from engine.documents import extract_document_text


def test_pdf_text_extraction_and_empty_pdf(sample_workspace: Path) -> None:
    mortgage_text = extract_document_text(sample_workspace / "scans" / "doc_a.pdf")
    assert "Nationwide" in mortgage_text
    assert "2025-03-15" in mortgage_text

    empty_text = extract_document_text(sample_workspace / "scans" / "scanned_blank.pdf")
    assert empty_text == ""


def test_classification_and_text_date_priority(sample_workspace: Path) -> None:
    cases = [
        ("scans/doc_a.pdf", "Mortgage", "Nationwide", "2025-03-15"),
        ("scans/doc_b.pdf", "Bank Statement", "Barclays", "2025-02-15"),
        ("bills/gas.pdf", "Utility Bill", "British_Gas", "2025-01-10"),
        ("receipts/shop.pdf", "Receipt", "Tesco", "2025-04-01"),
    ]
    for rel, expected_cat, expected_prov, expected_date in cases:
        text = extract_document_text(sample_workspace / rel)
        res = classify_document(text, filename=Path(rel).name, use_ollama=False)
        assert res["category"] == expected_cat
        assert res["provider"] == expected_prov
        assert res["document_date"] == expected_date
        assert 0.0 <= res["confidence"] <= 1.0


def test_date_extraction_formats() -> None:
    assert extract_document_date("Issued on 2025-11-05") == "2025-11-05"
    assert extract_document_date("Statement date 05/11/2025") == "2025-11-05"
    assert extract_document_date("Dated 5 November 2025") == "2025-11-05"
    assert extract_document_date("November 5, 2025") == "2025-11-05"
