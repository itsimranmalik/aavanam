"""Automatic trip and life-event clustering for media files."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from engine.media import _haversine_km
from engine.sanitizer import sanitize_component


def _parse_dt(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        return val
    if not val or not isinstance(val, str):
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def cluster_media_events(
    items: list[dict[str, Any]],
    *,
    max_time_gap_hours: float = 48.0,
    max_distance_km: float = 50.0,
    min_cluster_size: int = 2,
) -> list[dict[str, Any]]:
    """Group media items into trip/event clusters by time-gap and GPS-distance thresholds.

    Each input dict should include `captured_at` (ISO string or datetime) and optional
    `latitude`, `longitude`, and `location`. Returns copies annotated with `cluster_id`
    and `cluster_label` (e.g. `2026-07_Cornwall_Trip`).
    """
    dated: list[tuple[datetime, dict[str, Any]]] = []
    undated: list[dict[str, Any]] = []

    for item in items:
        copy = dict(item)
        dt = _parse_dt(copy.get("captured_at"))
        if dt is None:
            copy["cluster_id"] = None
            copy["cluster_label"] = None
            undated.append(copy)
        else:
            dated.append((dt, copy))

    dated.sort(key=lambda pair: pair[0])
    clusters: list[list[tuple[datetime, dict[str, Any]]]] = []

    for dt, item in dated:
        if not clusters:
            clusters.append([(dt, item)])
            continue

        prev_dt, prev_item = clusters[-1][-1]
        gap_hours = abs((dt - prev_dt).total_seconds()) / 3600.0
        same_event = gap_hours <= max_time_gap_hours

        lat1, lon1 = prev_item.get("latitude"), prev_item.get("longitude")
        lat2, lon2 = item.get("latitude"), item.get("longitude")
        if same_event and lat1 is not None and lon1 is not None and lat2 is not None and lon2 is not None:
            dist = _haversine_km(float(lat1), float(lon1), float(lat2), float(lon2))
            if dist > max_distance_km:
                same_event = False

        if same_event:
            clusters[-1].append((dt, item))
        else:
            clusters.append([(dt, item)])

    annotated: list[dict[str, Any]] = []
    for idx, group in enumerate(clusters, start=1):
        start_dt = group[0][0]
        locations = [str(it["location"]) for _, it in group if it.get("location")]
        primary_loc = max(set(locations), key=locations.count) if locations else "Event"
        clean_loc = sanitize_component(primary_loc)

        if len(group) >= min_cluster_size:
            cluster_id = f"cluster_{start_dt.strftime('%Y%m')}_{idx}"
            cluster_label = f"{start_dt.strftime('%Y-%m')}_{clean_loc}_Trip"
        else:
            cluster_id = None
            cluster_label = None

        for _, it in group:
            it["cluster_id"] = cluster_id
            it["cluster_label"] = cluster_label
            annotated.append(it)

    annotated.extend(undated)
    return annotated
