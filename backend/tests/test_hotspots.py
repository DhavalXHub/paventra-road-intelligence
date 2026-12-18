"""Hotspot analysis: geographic DBSCAN correctness, summaries, and the coordinator-only API."""
import math
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.core.config import settings
from app.db.database import AsyncSessionLocal
from app.models.report import DuplicateLink, Report, ReportStatus, SeverityLevel
from app.models.user import UserRole
from app.services.analytics.hotspots import dbscan_geo, find_hotspots, haversine_m
from support import client, make_report, make_user

M_PER_DEG_LAT = 111_194.93          # metres per degree of latitude on the sphere used by the implementation


def blob(rng, lat, lon, n, spread_m):
    d = spread_m / M_PER_DEG_LAT
    return lat + rng.normal(0, d, n), lon + rng.normal(0, d / math.cos(math.radians(lat)), n)


# ---------------------------------------------------------------- the algorithm

def test_recovers_known_clusters_and_leaves_isolated_reports_as_noise():
    rng = np.random.default_rng(1)
    parts = [blob(rng, 12.97, 77.59, 30, 30), blob(rng, 12.99, 77.62, 25, 30), blob(rng, 13.02, 77.55, 20, 30)]
    lat = np.concatenate([p[0] for p in parts] + [np.array([13.10, 12.90])])
    lon = np.concatenate([p[1] for p in parts] + [np.array([77.70, 77.50])])
    labels = dbscan_geo(lat, lon, eps_m=120, min_samples=4)
    truth = np.array([0] * 30 + [1] * 25 + [2] * 20)
    assert set(labels[:75]) == {0, 1, 2}
    for g in range(3):                                         # every true group maps to exactly one label
        assert len(set(labels[:75][truth == g])) == 1
    assert (labels[75:] == -1).all()


def test_distance_threshold_is_exact_in_metres():
    lat0, lon0 = 21.0, 72.0
    for gap, eps, joined in [(100, 101, True), (100, 99, False)]:
        lat = np.array([lat0, lat0 + gap / M_PER_DEG_LAT])
        assert abs(haversine_m(lat0, lon0, lat[1], lon0) - gap) < 0.5
        labels = dbscan_geo(lat, np.array([lon0, lon0]), eps_m=eps, min_samples=2)
        assert (labels[0] == labels[1] == 0) if joined else (labels == -1).all()


def test_min_samples_counts_the_point_itself():
    lat, lon = np.array([10.0, 10.00005, 10.0001]), np.array([70.0, 70.0, 70.0])
    assert (dbscan_geo(lat, lon, eps_m=30, min_samples=3) == 0).all()
    assert (dbscan_geo(lat, lon, eps_m=30, min_samples=4) == -1).all()


def test_clusters_form_across_the_antimeridian_and_empty_input_is_fine():
    lat = np.array([5.0, 5.0, 5.0])
    lon = np.array([179.9995, -179.9995, 179.9990])
    assert (dbscan_geo(lat, lon, eps_m=300, min_samples=3) == 0).all()
    assert dbscan_geo(np.array([]), np.array([]), 100, 3).size == 0


def test_invalid_parameters_are_rejected():
    for eps, k in [(0, 3), (-5, 3), (100, 0)]:
        with pytest.raises(ValueError):
            dbscan_geo(np.array([1.0]), np.array([1.0]), eps, k)


def test_matches_scikit_learn_on_city_scale_data():
    sk = pytest.importorskip("sklearn.cluster")
    from sklearn.metrics import adjusted_rand_score
    rng = np.random.default_rng(7)
    parts = [blob(rng, 12.97 + 0.01 * i, 77.59 + 0.012 * i, 40, 60) for i in range(6)]
    lat = np.concatenate([p[0] for p in parts] + [rng.uniform(12.9, 13.1, 60)])
    lon = np.concatenate([p[1] for p in parts] + [rng.uniform(77.5, 77.7, 60)])
    mine = dbscan_geo(lat, lon, eps_m=90, min_samples=5)
    ref = sk.DBSCAN(eps=90 / 6_371_008.8, min_samples=5, metric="haversine", algorithm="ball_tree").fit(
        np.radians(np.column_stack([lat, lon])))
    assert ((mine == -1) == (ref.labels_ == -1)).all()                   # identical noise set
    core = np.zeros(len(lat), dtype=bool)
    core[ref.core_sample_indices_] = True
    assert adjusted_rand_score(ref.labels_[core], mine[core]) == 1.0     # identical clusters on core points


def test_twenty_thousand_reports_cluster_in_a_few_seconds():
    rng = np.random.default_rng(3)
    lat, lon = rng.uniform(12.8, 13.2, 20000), rng.uniform(77.4, 77.8, 20000)
    started = time.perf_counter()
    dbscan_geo(lat, lon, eps_m=150, min_samples=3)
    assert time.perf_counter() - started < 10


# ---------------------------------------------------------------- summaries

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


def row(i, lat, lon, status="verified", severity="high", damage="pothole", score=50.0, age=5):
    return {"id": f"r{i}", "public_ref": f"PAV-{i}", "lat": lat, "lon": lon, "status": status, "severity": severity,
            "damage_type": damage, "priority_score": score, "created_at": NOW - timedelta(days=age)}


def test_hotspots_are_ranked_by_open_priority_and_closed_reports_do_not_count_as_open():
    a = [row(i, 12.9700 + i * 0.0001, 77.59, score=40) for i in range(4)]                       # 4 open x 40 = 160
    b = [row(10 + i, 13.0000 + i * 0.0001, 77.60, score=90, age=30) for i in range(3)]          # 3 open x 90 = 270
    c = [row(20 + i, 13.0300 + i * 0.0001, 77.61, status="resolved", score=99) for i in range(5)]  # all closed
    lone = [row(99, 13.5, 77.9)]
    hotspots, noise = find_hotspots(a + b + c + lone, eps_m=100, min_samples=3, now=NOW)
    assert noise == 1 and len(hotspots) == 3
    assert [h.total_open_priority for h in hotspots] == [270.0, 160.0, 0.0]
    assert [h.rank for h in hotspots] == [1, 2, 3]
    top = hotspots[0]
    assert top.count == 3 and top.open_count == 3 and top.max_priority == 90.0 and top.oldest_open_days == 30
    assert 12.99 < top.centre_lat < 13.01 and top.radius_m < 100
    assert top.severity_counts == {"high": 3} and top.damage_type_counts == {"pothole": 3}
    closed = hotspots[2]
    assert closed.open_count == 0 and closed.mean_priority is None and closed.oldest_open_days is None
    assert len(top.reports) == 3 and top.reports[0]["priority_score"] == 90.0


def test_no_rows_means_no_hotspots():
    assert find_hotspots([], 100, 3, now=NOW) == ([], 0)


# ---------------------------------------------------------------- API

@pytest.fixture()
def hotspots_on(monkeypatch):
    monkeypatch.setattr(settings, "HOTSPOT_ANALYSIS_ENABLED", True)


async def _place(rid, lat, lon, score=60.0, status=None, severity=SeverityLevel.HIGH):
    async with AsyncSessionLocal() as db:
        r = await db.get(Report, rid)
        r.latitude, r.longitude, r.priority_score, r.severity = lat, lon, score, severity
        if status:
            r.status = status
        await db.commit()


async def test_only_coordinators_and_admins_can_read_hotspots(hotspots_on):
    users = {r: await make_user(r) for r in (UserRole.CITIZEN, UserRole.REPAIR_TEAM, UserRole.COORDINATOR, UserRole.ADMIN)}
    async with client() as c:
        assert (await c.get("/api/v1/analytics/hotspots")).status_code == 401
        for role in (UserRole.CITIZEN, UserRole.REPAIR_TEAM):
            assert (await c.get("/api/v1/analytics/hotspots", headers=users[role].headers)).status_code == 403
        for role in (UserRole.COORDINATOR, UserRole.ADMIN):
            assert (await c.get("/api/v1/analytics/hotspots", headers=users[role].headers)).status_code == 200


async def test_switched_off_it_says_so_and_returns_nothing(monkeypatch):
    monkeypatch.setattr(settings, "HOTSPOT_ANALYSIS_ENABLED", False)
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        body = (await c.get("/api/v1/analytics/hotspots", headers=coord.headers)).json()
    assert body == {"enabled": False, "hotspots": []}


async def test_clusters_open_reports_and_skips_duplicates_closed_and_unlocated_ones(hotspots_on):
    coord = await make_user(UserRole.COORDINATOR)
    # The test database persists between runs, so use a patch of map that no earlier run can have used.
    rng = np.random.default_rng()
    lat0, lon0 = float(rng.uniform(-60, 60)), float(rng.uniform(-170, 170))
    ids = []
    for i in range(4):
        rid, _ = await make_report(status=ReportStatus.VERIFIED)
        await _place(rid, lat0 + i * 0.0001, lon0, score=50.0 + i)
        ids.append(rid)
    dup, _ = await make_report(status=ReportStatus.VERIFIED)
    await _place(dup, lat0 + 0.00005, lon0)
    closed, _ = await make_report(status=ReportStatus.RESOLVED)
    await _place(closed, lat0 + 0.00006, lon0)
    nowhere, _ = await make_report(status=ReportStatus.VERIFIED)          # no coordinates at all
    async with AsyncSessionLocal() as db:
        db.add(DuplicateLink(primary_report_id=ids[0], duplicate_report_id=dup, confirmed=True))
        await db.commit()
    async with client() as c:
        data = (await c.get("/api/v1/analytics/hotspots?eps_m=100&min_reports=3", headers=coord.headers)).json()
        mine = [h for h in data["hotspots"] if abs(h["centre_lat"] - lat0) < 0.01 and abs(h["centre_lon"] - lon0) < 0.01]
        assert data["enabled"] and len(mine) == 1
        listed = {r["id"] for r in mine[0]["reports"]}
        assert listed == set(ids)                                      # not the duplicate, the closed one or the unlocated one
        assert mine[0]["count"] == 4 and mine[0]["total_open_priority"] == 50 + 51 + 52 + 53
        with_closed = (await c.get("/api/v1/analytics/hotspots?eps_m=100&min_reports=3&include_closed=true",
                                   headers=coord.headers)).json()
        again = [h for h in with_closed["hotspots"] if abs(h["centre_lat"] - lat0) < 0.01 and abs(h["centre_lon"] - lon0) < 0.01][0]
        assert again["count"] == 5 and again["open_count"] == 4


async def test_parameters_are_validated_and_do_not_change_stored_data(hotspots_on):
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        for bad in ("eps_m=5", "eps_m=999999", "min_reports=1", "min_reports=500", "eps_m=abc"):
            assert (await c.get(f"/api/v1/analytics/hotspots?{bad}", headers=coord.headers)).status_code == 422
        ok = await c.get("/api/v1/analytics/hotspots?eps_m=300&min_reports=5", headers=coord.headers)
        assert ok.status_code == 200 and ok.json()["params"]["eps_m"] == 300
        assert "does not change any report's priority" in ok.json()["method"]
