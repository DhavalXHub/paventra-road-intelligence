"""Evaluate hotspot detection on synthetic maps where the true clusters are known.

    python hotspot_eval/run_eval.py

This measures whether the method recovers planted clusters and how fast it runs. It says nothing about real
road networks: there is no real labelled hotspot data. Results are written to hotspot_eval/results.json.
"""
import json
import math
import platform
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services.analytics.hotspots import dbscan_geo  # noqa: E402

M_PER_DEG = 111_194.93


def make_map(rng, n_clusters, per_cluster, spread_m, noise_fraction, box=0.2):
    lat0, lon0 = 12.9, 77.5
    lats, lons, truth = [], [], []
    for k in range(n_clusters):
        clat, clon = lat0 + rng.uniform(0, box), lon0 + rng.uniform(0, box)
        d = spread_m / M_PER_DEG
        lats.append(clat + rng.normal(0, d, per_cluster))
        lons.append(clon + rng.normal(0, d / math.cos(math.radians(clat)), per_cluster))
        truth += [k] * per_cluster
    n_noise = int(noise_fraction / (1 - noise_fraction) * n_clusters * per_cluster) if noise_fraction else 0
    lats.append(lat0 + rng.uniform(0, box, n_noise))
    lons.append(lon0 + rng.uniform(0, box, n_noise))
    truth += [-1] * n_noise
    return np.concatenate(lats), np.concatenate(lons), np.array(truth)


def score(truth, labels):
    from sklearn.metrics import adjusted_rand_score
    found = len(set(labels.tolist()) - {-1})
    planted = len(set(truth.tolist()) - {-1})
    noise_recall = float(((labels == -1) & (truth == -1)).sum() / max((truth == -1).sum(), 1))
    return {"adjusted_rand_index": round(float(adjusted_rand_score(truth, labels)), 3),
            "clusters_planted": planted, "clusters_found": found, "noise_correctly_left_out": round(noise_recall, 3)}


def main() -> int:
    rng = np.random.default_rng(42)
    quality = []
    for noise in (0.0, 0.2, 0.5):
        for eps, k in ((120, 5), (60, 5)):
            lat, lon, truth = make_map(rng, n_clusters=8, per_cluster=40, spread_m=25, noise_fraction=noise)
            quality.append({"noise_fraction": noise, "eps_m": eps, "min_reports": k, "points": len(lat),
                            **score(truth, dbscan_geo(lat, lon, eps, k))})
    speed = []
    for n in (1_000, 5_000, 20_000, 50_000):
        lat, lon, _ = make_map(rng, n_clusters=max(8, n // 200), per_cluster=100, spread_m=30, noise_fraction=0.5, box=0.5)
        lat, lon = lat[:n], lon[:n]
        t = time.perf_counter()
        dbscan_geo(lat, lon, 150, 3)
        speed.append({"points": int(len(lat)), "seconds": round(time.perf_counter() - t, 2)})
    out = {"environment": {"python": platform.python_version(), "machine": platform.processor() or platform.machine()},
           "caveat": "synthetic Gaussian clusters on uniform noise; real reports follow roads and are not guaranteed to behave this way",
           "recovery": quality, "runtime": speed}
    (Path(__file__).parent / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    for q in quality:
        print(q)
    print(speed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
