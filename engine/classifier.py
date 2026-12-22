"""Hybrid document classifier (regex/keyword rules + optional local Ollama)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

import httpx

CATEGORIES = (
    "Mortgage",
    "Bank Statement",
    "Utility Bill",
    "Tax",
    "Insurance",
    "ID/Passport",
    "Receipt",
    "Medical",
    "Other",
)

_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Mortgage", ("mortgage", "home loan", "repayment schedule", "loan account", "interest rate", "lender")),
    ("Bank Statement", ("bank statement", "account statement", "sort code", "iban", "opening balance", "closing balance", "direct debit")),
    ("Utility Bill", ("utility bill", "electricity", "gas bill", "water bill", "kwh", "meter reading", "energy statement", "broadband")),
    ("Tax", ("hmrc", "self assessment", "tax return", "p60", "p45", "income tax", "irs", "w-2", "1099", "national insurance")),
    ("Insurance", ("insurance", "policy number", "premium", "underwriter", "cover start", "renewal notice", "home insurance", "car insurance")),
    ("ID/Passport", ("passport", "driving licence", "driver license", "national identity", "birth certificate", "visa")),
    ("Medical", ("nhs", "hospital", "clinic", "prescription", "medical report", "patient", "diagnosis", "gp surgery")),
    ("Receipt", ("receipt", "subtotal", "vat", "order total", "thank you for shopping", "paid by card", "till", "invoice")),
)

_PROVIDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Nationwide", re.compile(r"\bnationwide\b", re.I)),
    ("Barclays", re.compile(r"\bbarclays\b", re.I)),
    ("HSBC", re.compile(r"\bhsbc\b", re.I)),
    ("Lloyds", re.compile(r"\blloyds\b", re.I)),
    ("Halifax", re.compile(r"\bhalifax\b", re.I)),
    ("Santander", re.compile(r"\bsantander\b", re.I)),
    ("NatWest", re.compile(r"\bnatwest\b", re.I)),
    ("Monzo", re.compile(r"\bmonzo\b", re.I)),
    ("HMRC", re.compile(r"\bhmrc\b|hm revenue", re.I)),
    ("NHS", re.compile(r"\bnhs\b", re.I)),
    ("British_Gas", re.compile(r"\bbritish\s+gas\b", re.I)),
    ("EDF_Energy", re.compile(r"\bedf\s*(energy)?\b", re.I)),
    ("Octopus_Energy", re.compile(r"\boctopus\s+energy\b", re.I)),
    ("Thames_Water", re.compile(r"\bthames\s+water\b", re.I)),
    ("Tesco", re.compile(r"\btesco\b", re.I)),
    ("Sainsburys", re.compile(r"\bsainsbury'?s\b", re.I)),
    ("Amazon", re.compile(r"\bamazon\b", re.I)),
    ("Aviva", re.compile(r"\baviva\b", re.I)),
    ("AXA", re.compile(r"\baxa\b", re.I)),
    ("Bupa", re.compile(r"\bbupa\b", re.I)),
)

_DATE_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"), ("%Y-%m-%d",)),
    (re.compile(r"\b(\d{2}/\d{2}/\d{4})\b"), ("%d/%m/%Y", "%m/%d/%Y")),
    (re.compile(r"\b(\d{2}-\d{2}-\d{4})\b"), ("%d-%m-%Y", "%m-%d-%Y")),
    (re.compile(r"\b(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b"), ("%d %B %Y", "%d %b %Y")),
    (re.compile(r"\b([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\b"), ("%B %d, %Y", "%b %d, %Y")),
)


def extract_document_date(text: str) -> str | None:
    """Extract the primary document date from text as ISO YYYY-MM-DD."""
    if not text:
        return None
    for pattern, formats in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            raw_date = match.group(1)
            for fmt in formats:
                try:
                    dt = datetime.strptime(raw_date, fmt)
                    if 1970 <= dt.year <= 2100:
                        return dt.strftime("%Y-%m-%d")
                except ValueError:
                    continue
    return None


def _rule_based_classify(text: str, filename: str = "") -> dict[str, Any]:
    combined = f"{filename}\n{text}".strip()
    lower = combined.lower()

    best_category = "Other"
    best_hits = 0
    for category, keywords in _CATEGORY_RULES:
        hits = sum(1 for kw in keywords if kw in lower)
        if hits > best_hits:
            best_hits = hits
            best_category = category

    provider = "Unknown"
    for prov_name, pattern in _PROVIDER_PATTERNS:
        if pattern.search(combined):
            provider = prov_name
            break

    doc_date = extract_document_date(text) or extract_document_date(filename)
    confidence = min(0.95, 0.35 + 0.15 * best_hits + (0.1 if provider != "Unknown" else 0.0))
    if best_category == "Other" and best_hits == 0:
        confidence = 0.25

    return {
        "category": best_category,
        "provider": provider,
        "document_date": doc_date,
        "confidence": round(confidence, 2),
    }


def _classify_with_ollama(
    text: str,
    model: str = "llama3.2",
    endpoint: str = "http://localhost:11434/api/generate",
) -> dict[str, Any] | None:
    prompt = (
        "Classify this document and return ONLY valid JSON with keys: "
        "category (one of: Mortgage, Bank Statement, Utility Bill, Tax, Insurance, ID/Passport, Receipt, Medical, Other), "
        "provider (short organization name or Unknown), "
        "document_date (YYYY-MM-DD or null), "
        "confidence (float 0.0 to 1.0).\n\n"
        f"Document text:\n{text[:3000]}"
    )
    try:
        resp = httpx.post(
            endpoint,
            json={"model": model, "prompt": prompt, "stream": False, "format": "json"},
            timeout=15.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        raw_response = payload.get("response", "")
        parsed = json.loads(raw_response)
        if not isinstance(parsed, dict):
            return None
        category = parsed.get("category", "Other")
        if category not in CATEGORIES:
            category = "Other"
        provider = str(parsed.get("provider") or "Unknown").strip() or "Unknown"
        doc_date = parsed.get("document_date")
        if doc_date is not None:
            doc_date = extract_document_date(str(doc_date))
        conf = float(parsed.get("confidence", 0.75))
        conf = max(0.0, min(1.0, conf))
        return {
            "category": category,
            "provider": provider,
            "document_date": doc_date,
            "confidence": round(conf, 2),
        }
    except Exception:
        return None


def classify_document(
    text: str,
    filename: str = "",
    use_ollama: bool = False,
    ollama_model: str = "llama3.2",
) -> dict[str, Any]:
    """Classify a document into `{category, provider, document_date, confidence}`."""
    baseline = _rule_based_classify(text, filename=filename)
    if use_ollama and text.strip():
        llm_result = _classify_with_ollama(text, model=ollama_model)
        if llm_result is not None:
            if not llm_result.get("document_date") and baseline.get("document_date"):
                llm_result["document_date"] = baseline["document_date"]
            if llm_result.get("provider") == "Unknown" and baseline.get("provider") != "Unknown":
                llm_result["provider"] = baseline["provider"]
            return llm_result
    return baseline
