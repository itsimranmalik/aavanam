"""Destination path planner for media and documents (dry-run staging only)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from engine.classifier import classify_document
from engine.db import Database
from engine.documents import extract_document_text, is_receipt_or_document_photo
from engine.media import extract_media_metadata
from engine.sanitizer import resolve_collision, sanitize_component, sanitize_filename


def _parse_iso_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d")
    except ValueError:
        return None


def build_media_destination(
    output_root: Path,
    *,
    captured_at: datetime,
    location: str | None,
    extension: str,
) -> Path:
    """Build `Media/{YYYY}/{MM}_{Location_Or_Unsorted}/{YYYY-MM-DD_HHMM}_{Location}.{ext}`."""
    year = captured_at.strftime("%Y")
    month = captured_at.strftime("%m")
    loc_label = sanitize_component(location or "Unsorted")
    month_folder = f"{month}_{loc_label}"
    stamp = captured_at.strftime("%Y-%m-%d_%H%M")
    ext = extension if extension.startswith(".") else f".{extension}" if extension else ""
    filename = sanitize_filename(f"{stamp}_{loc_label}{ext}")
    return output_root / "Media" / year / month_folder / filename


def build_document_destination(
    output_root: Path,
    *,
    category: str,
    provider: str,
    doc_date: datetime,
    extension: str,
) -> Path:
    """Build `Documents/{Category}/{YYYY}/{YYYY-MM-DD}_{Provider}_{Category}.{ext}`."""
    clean_cat = sanitize_component(category or "Other")
    clean_prov = sanitize_component(provider or "Unknown")
    year = doc_date.strftime("%Y")
    date_part = doc_date.strftime("%Y-%m-%d")
    ext = extension if extension.startswith(".") else f".{extension}" if extension else ""
    filename = sanitize_filename(f"{date_part}_{clean_prov}_{clean_cat}{ext}")
    return output_root / "Documents" / clean_cat / year / filename


def plan_directory(
    source_root: Path | str,
    db: Database,
    output_root: Path | str | None = None,
    use_ollama: bool = False,
    ollama_model: str = "llama3.2",
) -> list[dict[str, Any]]:
    """Analyze scanned files, extract metadata, and stage proposed moves without moving files."""
    src_root = Path(source_root).resolve()
    out_root = Path(output_root).resolve() if output_root else src_root

    db.clear_pending_actions()
    files = db.get_all_files()
    reserved: set[Path] = set()
    staged: list[dict[str, Any]] = []

    for record in files:
        file_id = int(record["id"])
        src_path = Path(record["path"])
        if not src_path.exists():
            continue

        ext = record["extension"] or src_path.suffix.lower()
        file_type = record["file_type"]
        is_dup = bool(record["is_duplicate"])

        if is_dup:
            dup_name = sanitize_filename(src_path.name)
            candidate = out_root / "Duplicates" / dup_name
            dest_path = resolve_collision(candidate, reserved=reserved)
            reserved.add(dest_path.resolve())
            action_id = db.stage_action(
                file_id=file_id,
                source_path=src_path,
                dest_path=dest_path,
                action_type="MOVE",
                reason="Exact duplicate (SHA-256 match)",
            )
            staged.append({"id": action_id, "source_path": str(src_path), "dest_path": str(dest_path)})
            continue

        if file_type == "media":
            text = extract_document_text(src_path)
            if text and is_receipt_or_document_photo(src_path, extracted_text=text):
                cls = classify_document(text, filename=src_path.name, use_ollama=use_ollama, ollama_model=ollama_model)
                doc_dt = _parse_iso_date(cls.get("document_date")) or datetime.fromtimestamp(float(record["mtime"]))
                db.upsert_metadata(
                    file_id=file_id,
                    category=cls["category"],
                    provider=cls["provider"],
                    document_date=cls["document_date"] or doc_dt.strftime("%Y-%m-%d"),
                    confidence=cls["confidence"],
                    extracted_text=text,
                    raw_data=cls,
                )
                candidate = build_document_destination(
                    out_root,
                    category=cls["category"],
                    provider=cls["provider"],
                    doc_date=doc_dt,
                    extension=ext,
                )
                reason = f"Receipt/Document photo ({cls['category']})"
            else:
                meta = extract_media_metadata(src_path)
                captured = meta.captured_at or datetime.fromtimestamp(float(record["mtime"]))
                db.upsert_metadata(
                    file_id=file_id,
                    captured_at=captured.isoformat(),
                    latitude=meta.latitude,
                    longitude=meta.longitude,
                    location=meta.location,
                    raw_data={"source": meta.source},
                )
                candidate = build_media_destination(
                    out_root,
                    captured_at=captured,
                    location=meta.location,
                    extension=ext,
                )
                reason = f"Media ({meta.location or 'Unsorted'})"
        else:
            text = extract_document_text(src_path)
            cls = classify_document(text, filename=src_path.name, use_ollama=use_ollama, ollama_model=ollama_model)
            doc_dt = _parse_iso_date(cls.get("document_date")) or datetime.fromtimestamp(float(record["mtime"]))
            db.upsert_metadata(
                file_id=file_id,
                category=cls["category"],
                provider=cls["provider"],
                document_date=cls["document_date"] or doc_dt.strftime("%Y-%m-%d"),
                confidence=cls["confidence"],
                extracted_text=text,
                raw_data=cls,
            )
            candidate = build_document_destination(
                out_root,
                category=cls["category"],
                provider=cls["provider"],
                doc_date=doc_dt,
                extension=ext,
            )
            reason = f"Document ({cls['category']} / {cls['provider']})"

        dest_path = resolve_collision(candidate, reserved=reserved)
        reserved.add(dest_path.resolve())
        action_id = db.stage_action(
            file_id=file_id,
            source_path=src_path,
            dest_path=dest_path,
            action_type="MOVE",
            reason=reason,
        )
        staged.append({"id": action_id, "source_path": str(src_path), "dest_path": str(dest_path)})

    return staged
