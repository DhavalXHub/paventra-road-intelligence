"""Geographic hotspot detection: groups nearby open reports with DBSCAN.

Why DBSCAN: the number of hotspots is not known in advance, reports that are far from every other report should
stay unclustered ("noise") instead of being forced into a group, and clusters can have any shape, such as
damage strung along one road. Distances are great-circle distances in metres, so the radius means the same
thing everywhere. Implemented on scipy's k-d tree (already a dependency); the tests compare it with scikit-learn.

This is descriptive analytics. It does not create a new priority: it ranks hotspots by the sum of the official
fuzzy priority scores of their open reports, and every number shown is derived from stored report data.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
from scipy.spatial import cKDTree

EARTH_RADIUS_M = 6_371_008.8
CLOSED_STATUSES = frozenset({"resolved", "rejected"})


def _unit_vectors(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    phi, lam = np.radians(lat), np.radians(lon)
    return np.column_stack((np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def dbscan_geo(lat: np.ndarray, lon: np.ndarray, eps_m: float, min_samples: int) -> np.ndarray:
    """Cluster labels (0, 1, ... in order of discovery; -1 = noise).

    A point is a core point when at least ``min_samples`` points (itself included) lie within ``eps_m`` metres.
    Clusters grow through core points; a non-core point inside a cluster's reach joins the first cluster that
    reaches it. Points are compared by straight-line (chord) distance between their positions on the unit
    sphere, which is exactly equivalent to a great-circle distance threshold.
    """
    if eps_m <= 0 or min_samples < 1:
        raise ValueError("eps_m must be positive and min_samples at least 1")
    lat, lon = np.asarray(lat, dtype=float), np.asarray(lon, dtype=float)
    n = len(lat)
    labels = np.full(n, -1, dtype=int)
    if n == 0:
        return labels
    xyz = _unit_vectors(lat, lon)
    chord = 2.0 * math.sin(min(eps_m / EARTH_RADIUS_M, math.pi) / 2.0)
    neighbours = cKDTree(xyz).query_ball_point(xyz, r=chord * (1 + 1e-12))
    is_core = np.fromiter((len(nb) >= min_samples for nb in neighbours), dtype=bool, count=n)
    cluster = 0
    for i in range(n):
        if labels[i] != -1 or not is_core[i]:
            continue
        labels[i] = cluster
        frontier = [i]
        while frontier:
            current = frontier.pop()
            for j in neighbours[current]:
                if labels[j] == -1:
                    labels[j] = cluster
                    if is_core[j]:
                        frontier.append(j)
        cluster += 1
    return labels


@dataclass
class Hotspot:
    rank: int
    count: int
    open_count: int
    centre_lat: float
    centre_lon: float
    radius_m: float
    total_open_priority: float
    mean_priority: float | None
    max_priority: float | None
    oldest_open_days: int | None
    severity_counts: dict[str, int]
    damage_type_counts: dict[str, int]
    reports: list[dict] = field(default_factory=list)


def find_hotspots(rows: list[dict], eps_m: float = 150.0, min_samples: int = 3, now: datetime | None = None,
                  max_reports_listed: int = 25) -> tuple[list[Hotspot], int]:
    """Cluster ``rows`` (dicts with id, public_ref, lat, lon, status, severity, damage_type, priority_score,
    created_at) and summarise each cluster. Returns (hotspots ranked most to least pressing, noise count)."""
    now = now or datetime.now(timezone.utc)
    if not rows:
        return [], 0
    lat = np.array([r["lat"] for r in rows], dtype=float)
    lon = np.array([r["lon"] for r in rows], dtype=float)
    labels = dbscan_geo(lat, lon, eps_m, min_samples)
    noise = int((labels == -1).sum())
    hotspots: list[Hotspot] = []
    for label in sorted(set(labels.tolist()) - {-1}):
        members = [rows[i] for i in np.flatnonzero(labels == label)]
        xyz = _unit_vectors(np.array([m["lat"] for m in members]), np.array([m["lon"] for m in members]))
        centre = xyz.mean(axis=0)
        centre /= np.linalg.norm(centre)
        c_lat, c_lon = math.degrees(math.asin(centre[2])), math.degrees(math.atan2(centre[1], centre[0]))
        radius = max(haversine_m(c_lat, c_lon, m["lat"], m["lon"]) for m in members)
        open_members = [m for m in members if m["status"] not in CLOSED_STATUSES]
        scores = [m["priority_score"] for m in open_members if m["priority_score"] is not None]
        ages = [(now - m["created_at"]).days for m in open_members if m.get("created_at")]
        ordered = sorted(members, key=lambda m: -(m["priority_score"] or 0))
        hotspots.append(Hotspot(
            rank=0, count=len(members), open_count=len(open_members),
            centre_lat=round(c_lat, 6), centre_lon=round(c_lon, 6), radius_m=round(radius, 1),
            total_open_priority=round(sum(scores), 1),
            mean_priority=round(sum(scores) / len(scores), 1) if scores else None,
            max_priority=round(max(scores), 1) if scores else None,
            oldest_open_days=max(ages) if ages else None,
            severity_counts=dict(Counter(m["severity"] or "unknown" for m in members)),
            damage_type_counts=dict(Counter(m["damage_type"] or "unknown" for m in members)),
            reports=[{"id": m["id"], "public_ref": m["public_ref"], "status": m["status"],
                      "priority_score": m["priority_score"]} for m in ordered[:max_reports_listed]],
        ))
    hotspots.sort(key=lambda h: (-h.total_open_priority, -h.count))
    for i, h in enumerate(hotspots, 1):
        h.rank = i
    return hotspots, noise
