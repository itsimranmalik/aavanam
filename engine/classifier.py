"""Hybrid document classifier (YAML rule packs + optional local Ollama / llama-cpp)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from engine.security import is_loopback_url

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

DEFAULT_RULES_DIR = Path(__file__).resolve().parent.parent / "rules"

_DEFAULT_CATEGORY_RULES: dict[str, tuple[str, ...]] = {
    "Mortgage": ("mortgage", "home loan", "repayment schedule", "loan account", "interest rate", "lender"),
    "Bank Statement": ("bank statement", "account statement", "sort code", "iban", "opening balance", "closing balance", "direct debit"),
    "Utility Bill": ("utility bill", "electricity", "gas bill", "water bill", "kwh", "meter reading", "energy statement", "broadband"),
    "Tax": ("hmrc", "self assessment", "tax return", "p60", "p45", "income tax", "irs", "w-2", "1099", "national insurance"),
    "Insurance": ("insurance", "policy number", "premium", "underwriter", "cover start", "renewal notice", "home insurance", "car insurance"),
    "ID/Passport": ("passport", "driving licence", "driver license", "national identity", "birth certificate", "visa"),
    "Medical": ("nhs", "hospital", "clinic", "prescription", "medical report", "patient", "diagnosis", "gp surgery"),
    "Receipt": ("receipt", "subtotal", "vat", "order total", "thank you for shopping", "paid by card", "till", "invoice"),
}

_DEFAULT_PROVIDERS: dict[str, str] = {
    "Nationwide": r"\bnationwide\b",
    "Barclays": r"\bbarclays\b",
    "HSBC": r"\bhsbc\b",
    "Lloyds": r"\blloyds\b",
    "Halifax": r"\bhalifax\b",
    "Santander": r"\bsantander\b",
    "NatWest": r"\bnatwest\b",
    "Monzo": r"\bmonzo\b",
    "HMRC": r"\bhmrc\b|hm revenue",
    "NHS": r"\bnhs\b",
    "British_Gas": r"\bbritish\s+gas\b",
    "EDF_Energy": r"\bedf\s*(energy)?\b",
    "Octopus_Energy": r"\boctopus\s+energy\b",
    "Thames_Water": r"\bthames\s+water\b",
    "Tesco": r"\btesco\b",
    "Sainsburys": r"\bsainsbury'?s\b",
    "Amazon": r"\bamazon\b",
    "Aviva": r"\baviva\b",
    "AXA": r"\baxa\b",
    "Bupa": r"\bbupa\b",
}

_DATE_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"), ("%Y-%m-%d",)),
    (re.compile(r"\b(\d{2}/\d{2}/\d{4})\b"), ("%d/%m/%Y", "%m/%d/%Y")),
    (re.compile(r"\b(\d{2}-\d{2}-\d{4})\b"), ("%d-%m-%Y", "%m-%d-%Y")),
    (re.compile(r"\b(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b"), ("%d %B %Y", "%d %b %Y")),
    (re.compile(r"\b([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\b"), ("%B %d, %Y", "%b %d, %Y")),
)


def load_rule_packs(
    rules_dir: Path | str | None = None,
) -> tuple[dict[str, list[str]], list[tuple[str, re.Pattern[str]]]]:
    """Load YAML country rule packs from `rules_dir`, merged with built-in defaults."""
    cat_map: dict[str, list[str]] = {k: list(v) for k, v in _DEFAULT_CATEGORY_RULES.items()}
    prov_patterns: dict[str, str] = dict(_DEFAULT_PROVIDERS)

    target_dir = Path(rules_dir) if rules_dir is not None else DEFAULT_RULES_DIR
    if target_dir.exists() and target_dir.is_dir():
        for yaml_file in sorted(target_dir.glob("*.y*ml")):
            try:
                data = yaml.safe_load(yaml_file.read_text(encoding="utf-8")) or {}
                if not isinstance(data, dict):
                    continue
                cats = data.get("categories") or {}
                if isinstance(cats, dict):
                    for cat_name, cfg in cats.items():
                        kws = cfg.get("keywords", []) if isinstance(cfg, dict) else []
                        if isinstance(kws, list):
                            existing = cat_map.setdefault(str(cat_name), [])
                            for kw in kws:
                                kw_s = str(kw).strip().lower()
                                if kw_s and kw_s not in existing:
                                    existing.append(kw_s)
                provs = data.get("providers") or {}
                if isinstance(provs, dict):
                    for prov_name, regex_str in provs.items():
                        if isinstance(regex_str, str) and regex_str.strip():
                            prov_patterns[str(prov_name)] = regex_str
            except Exception:
                continue

    compiled_provs: list[tuple[str, re.Pattern[str]]] = []
    for name, pattern in prov_patterns.items():
        try:
            compiled_provs.append((name, re.compile(pattern, re.I)))
        except re.error:
            continue

    return cat_map, compiled_provs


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


def _rule_based_classify(
    text: str,
    filename: str = "",
    rules_dir: Path | str | None = None,
) -> dict[str, Any]:
    cat_map, compiled_provs = load_rule_packs(rules_dir=rules_dir)
    combined = f"{filename}\n{text}".strip()
    lower = combined.lower()

    best_category = "Other"
    best_hits = 0
    for category, keywords in cat_map.items():
        hits = sum(1 for kw in keywords if kw in lower)
        if hits > best_hits:
            best_hits = hits
            best_category = category

    provider = "Unknown"
    for prov_name, pattern in compiled_provs:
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


def _parse_llm_json(raw_response: str) -> dict[str, Any] | None:
    try:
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
        conf = max(0.0, min(1.0, float(parsed.get("confidence", 0.75))))
        return {
            "category": category,
            "provider": provider,
            "document_date": doc_date,
            "confidence": round(conf, 2),
        }
    except Exception:
        return None


def _classify_with_ollama(
    text: str,
    model: str = "llama3.2",
    endpoint: str = "http://localhost:11434/api/generate",
    strict_offline: bool = False,
) -> dict[str, Any] | None:
    if strict_offline and not is_loopback_url(endpoint):
        return None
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
        return _parse_llm_json(payload.get("response", ""))
    except Exception:
        return None


def _classify_with_llama_cpp(text: str, model_path: str | None) -> dict[str, Any] | None:
    """Optional embedded local LLM adapter using llama-cpp-python."""
    if not model_path or not Path(model_path).exists():
        return None
    try:
        from llama_cpp import Llama  # type: ignore[import-not-found]

        llm = Llama(model_path=model_path, n_ctx=2048, verbose=False)
        prompt = (
            "Return JSON only with keys category, provider, document_date, confidence for:\n"
            f"{text[:2000]}"
        )
        out = llm(prompt, max_tokens=160, temperature=0.1)
        raw = out["choices"][0]["text"]
        return _parse_llm_json(raw)
    except Exception:
        return None


def classify_document(
    text: str,
    filename: str = "",
    use_ollama: bool = False,
    ollama_model: str = "llama3.2",
    rules_dir: Path | str | None = None,
    strict_offline: bool = False,
    use_llama_cpp: bool = False,
    llama_model_path: str | None = None,
) -> dict[str, Any]:
    """Classify a document into `{category, provider, document_date, confidence}`."""
    baseline = _rule_based_classify(text, filename=filename, rules_dir=rules_dir)

    llm_result: dict[str, Any] | None = None
    if use_llama_cpp and text.strip():
        llm_result = _classify_with_llama_cpp(text, llama_model_path)
    elif use_ollama and text.strip():
        llm_result = _classify_with_ollama(text, model=ollama_model, strict_offline=strict_offline)

    if llm_result is not None:
        if not llm_result.get("document_date") and baseline.get("document_date"):
            llm_result["document_date"] = baseline["document_date"]
        if llm_result.get("provider") == "Unknown" and baseline.get("provider") != "Unknown":
            llm_result["provider"] = baseline["provider"]
        return llm_result
    return baseline
