"""Destination path planner for media, trip clusters, and documents (dry-run staging)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from engine.classifier import classify_document
from engine.clustering import cluster_media_events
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
    schema_style: str = "Standard",
    cluster_label: str | None = None,
) -> Path:
    """Build destination path for a media file respecting the selected naming schema."""
    year = captured_at.strftime("%Y")
    month = captured_at.strftime("%m")
    loc_label = sanitize_component(location or "Unsorted")
    stamp = captured_at.strftime("%Y-%m-%d_%H%M")
    ext = extension if extension.startswith(".") else f".{extension}" if extension else ""
    filename = sanitize_filename(f"{stamp}_{loc_label}{ext}")

    if schema_style == "Flat":
        return output_root / "Media" / filename
    if schema_style == "Compact":
        return output_root / "Media" / f"{year}-{month}" / filename
    if cluster_label:
        return output_root / "Media" / year / sanitize_component(cluster_label) / filename
    month_folder = f"{month}_{loc_label}"
    return output_root / "Media" / year / month_folder / filename


def build_document_destination(
    output_root: Path,
    *,
    category: str,
    provider: str,
    doc_date: datetime,
    extension: str,
    schema_style: str = "Standard",
    is_receipt_photo: bool = False,
) -> Path:
    """Build destination path for a document or receipt photo."""
    clean_cat = sanitize_component(category or "Other")
    clean_prov = sanitize_component(provider or "Unknown")
    year = doc_date.strftime("%Y")
    date_part = doc_date.strftime("%Y-%m-%d")
    ext = extension if extension.startswith(".") else f".{extension}" if extension else ""

    if is_receipt_photo:
        filename = sanitize_filename(f"{date_part}_{clean_prov}_Receipt{ext}")
        return output_root / "Documents" / "Finance" / "Receipts" / year / filename

    filename = sanitize_filename(f"{date_part}_{clean_prov}_{clean_cat}{ext}")
    if schema_style == "Flat":
        return output_root / "Documents" / filename
    if schema_style == "Compact":
        return output_root / "Documents" / clean_cat / filename
    return output_root / "Documents" / clean_cat / year / filename


def plan_directory(
    source_root: Path | str,
    db: Database,
    output_root: Path | str | None = None,
    use_ollama: bool = False,
    ollama_model: str = "llama3.2",
    schema_style: str = "Standard",
    cluster_events: bool = False,
    rules_dir: Path | str | None = None,
    strict_offline: bool = False,
) -> list[dict[str, Any]]:
    """Analyze scanned files, extract metadata, and stage proposed moves without moving files."""
    src_root = Path(source_root).resolve()
    out_root = Path(output_root).resolve() if output_root else src_root

    db.clear_pending_actions()
    files = db.get_all_files()
    reserved: set[Path] = set()
    staged: list[dict[str, Any]] = []
    media_candidates: list[dict[str, Any]] = []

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
                cls = classify_document(
                    text,
                    filename=src_path.name,
                    use_ollama=use_ollama,
                    ollama_model=ollama_model,
                    rules_dir=rules_dir,
                    strict_offline=strict_offline,
                )
                doc_dt = _parse_iso_date(cls.get("document_date")) or datetime.fromtimestamp(float(record["mtime"]))
                db.upsert_metadata(
                    file_id=file_id,
                    category="Receipt",
                    provider=cls["provider"],
                    document_date=cls["document_date"] or doc_dt.strftime("%Y-%m-%d"),
                    confidence=cls["confidence"],
                    extracted_text=text,
                    raw_data=cls,
                )
                candidate = build_document_destination(
                    out_root,
                    category="Receipt",
                    provider=cls["provider"],
                    doc_date=doc_dt,
                    extension=ext,
                    schema_style=schema_style,
                    is_receipt_photo=True,
                )
                dest_path = resolve_collision(candidate, reserved=reserved)
                reserved.add(dest_path.resolve())
                action_id = db.stage_action(
                    file_id=file_id,
                    source_path=src_path,
                    dest_path=dest_path,
                    action_type="MOVE",
                    reason="Receipt/Document photo (Finance/Receipts)",
                )
                staged.append({"id": action_id, "source_path": str(src_path), "dest_path": str(dest_path)})
            else:
                meta = extract_media_metadata(src_path)
                captured = meta.captured_at or datetime.fromtimestamp(float(record["mtime"]))
                media_candidates.append(
                    {
                        "file_id": file_id,
                        "src_path": src_path,
                        "ext": ext,
                        "captured_at": captured,
                        "latitude": meta.latitude,
                        "longitude": meta.longitude,
                        "location": meta.location,
                        "source": meta.source,
                    }
                )
        else:
            text = extract_document_text(src_path)
            cls = classify_document(
                text,
                filename=src_path.name,
                use_ollama=use_ollama,
                ollama_model=ollama_model,
                rules_dir=rules_dir,
                strict_offline=strict_offline,
            )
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
                schema_style=schema_style,
            )
            dest_path = resolve_collision(candidate, reserved=reserved)
            reserved.add(dest_path.resolve())
            action_id = db.stage_action(
                file_id=file_id,
                source_path=src_path,
                dest_path=dest_path,
                action_type="MOVE",
                reason=f"Document ({cls['category']} / {cls['provider']})",
            )
            staged.append({"id": action_id, "source_path": str(src_path), "dest_path": str(dest_path)})

    if media_candidates:
        clustered = cluster_media_events(media_candidates) if cluster_events else media_candidates
        for item in clustered:
            file_id = int(item["file_id"])
            src_path = Path(item["src_path"])
            captured = item["captured_at"]
            cluster_label = item.get("cluster_label") if cluster_events else None
            db.upsert_metadata(
                file_id=file_id,
                captured_at=captured.isoformat(),
                latitude=item.get("latitude"),
                longitude=item.get("longitude"),
                location=item.get("location"),
                raw_data={"source": item.get("source"), "cluster_label": cluster_label},
            )
            candidate = build_media_destination(
                out_root,
                captured_at=captured,
                location=item.get("location"),
                extension=str(item["ext"]),
                schema_style=schema_style,
                cluster_label=cluster_label,
            )
            dest_path = resolve_collision(candidate, reserved=reserved)
            reserved.add(dest_path.resolve())
            reason = f"Media ({cluster_label})" if cluster_label else f"Media ({item.get('location') or 'Unsorted'})"
            action_id = db.stage_action(
                file_id=file_id,
                source_path=src_path,
                dest_path=dest_path,
                action_type="MOVE",
                reason=reason,
            )
            staged.append({"id": action_id, "source_path": str(src_path), "dest_path": str(dest_path)})

    return staged
