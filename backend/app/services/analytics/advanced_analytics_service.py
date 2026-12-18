"""Statistical analytics derived from offline RDD2022 BDA Parquet outputs.

All metrics are computed from actual data — no hardcoded values.
"""

from __future__ import annotations

import math
from typing import Any

from app.services.analytics import bda as _bda


def get_advanced_analytics() -> dict[str, Any]:
    """Compute per-class statistics, outlier detection and imbalance metrics."""
    obj_df = _bda._get_cached_df("objects").copy()
    img_df = _bda._get_cached_df("images").copy()

    # ── Per-class bbox_area statistics ────────────────────────────────────────
    class_stats: dict[str, Any] = {}
    if "damage_class" in obj_df.columns and "bbox_area" in obj_df.columns:
        for cls, grp in obj_df.groupby("damage_class")["bbox_area"]:
            std_val = float(grp.std()) if len(grp) > 1 else None
            class_stats[str(cls)] = {
                "count": int(len(grp)),
                "mean_area": round(float(grp.mean()), 2),
                "median_area": round(float(grp.median()), 2),
                "std_area": round(std_val, 2) if std_val is not None and not math.isnan(std_val) else None,
                "q25": round(float(grp.quantile(0.25)), 2),
                "q75": round(float(grp.quantile(0.75)), 2),
                "min_area": int(grp.min()),
                "max_area": int(grp.max()),
            }

    # ── Object count distribution from images ─────────────────────────────────
    obj_count_dist: dict[str, int] = {}
    if "object_count" in img_df.columns:
        dist = img_df["object_count"].value_counts().sort_index()
        obj_count_dist = {str(int(k)): int(v) for k, v in dist.items()}

    # ── IQR outlier detection on image object_count ───────────────────────────
    outliers_by_object_count: list[dict[str, Any]] = []
    iqr_threshold = 0.0
    if "object_count" in img_df.columns:
        q1 = float(img_df["object_count"].quantile(0.25))
        q3 = float(img_df["object_count"].quantile(0.75))
        iqr = q3 - q1
        iqr_threshold = q3 + 1.5 * iqr
        mask = img_df["object_count"] > iqr_threshold
        cols = [c for c in ["image_id", "filename", "object_count"] if c in img_df.columns]
        outliers_by_object_count = img_df[mask][cols].head(20).to_dict(orient="records")

    # ── Z-score outlier detection on bbox_area ────────────────────────────────
    outliers_by_bbox_area: list[dict[str, Any]] = []
    if "bbox_area" in obj_df.columns:
        mean_a = float(obj_df["bbox_area"].mean())
        std_a = float(obj_df["bbox_area"].std())
        if std_a > 0:
            obj_df["_z"] = (obj_df["bbox_area"] - mean_a) / std_a
            mask = obj_df["_z"].abs() > 3
            cols = [c for c in ["image_id", "damage_class", "bbox_area"] if c in obj_df.columns]
            raw = obj_df[mask][cols].head(20).to_dict(orient="records")
            outliers_by_bbox_area = [
                {k: (round(float(v), 2) if isinstance(v, float) else v) for k, v in row.items()}
                for row in raw
            ]

    # ── Class imbalance ───────────────────────────────────────────────────────
    dominant_class = ""
    rarest_class = ""
    class_imbalance_ratio = 0.0
    if "damage_class" in obj_df.columns:
        counts = obj_df["damage_class"].value_counts()
        dominant_class = str(counts.idxmax())
        rarest_class = str(counts.idxmin())
        if counts.min() > 0:
            class_imbalance_ratio = round(float(counts.max() / counts.min()), 2)

    # ── Annotation density percentiles ────────────────────────────────────────
    annotation_density_percentiles: dict[str, float] = {}
    if "object_count" in img_df.columns:
        for p in [10, 25, 50, 75, 90, 95, 99]:
            annotation_density_percentiles[f"p{p}"] = round(
                float(img_df["object_count"].quantile(p / 100)), 2
            )

    # ── Multi-class images ────────────────────────────────────────────────────
    images_with_multiple_classes = 0
    images_with_3_plus_classes = 0
    if "damage_class" in obj_df.columns and "image_id" in obj_df.columns:
        cls_per_img = obj_df.groupby("image_id")["damage_class"].nunique()
        images_with_multiple_classes = int((cls_per_img >= 2).sum())
        images_with_3_plus_classes = int((cls_per_img >= 3).sum())

    # ── Bounding box dimension stats ─────────────────────────────────────────
    bbox_width_stats: dict[str, float] = {}
    bbox_height_stats: dict[str, float] = {}
    aspect_ratio_stats: dict[str, float] = {}
    if "bbox_width" in obj_df.columns and "bbox_height" in obj_df.columns:
        for col, target in [("bbox_width", bbox_width_stats), ("bbox_height", bbox_height_stats)]:
            desc = obj_df[col].describe()
            for stat in ["mean", "std", "min", "25%", "50%", "75%", "max"]:
                target[stat] = round(float(desc[stat]), 2)
        obj_df["_aspect_ratio"] = obj_df["bbox_width"] / obj_df["bbox_height"]
        desc_ar = obj_df["_aspect_ratio"].describe()
        for stat in ["mean", "std", "min", "25%", "50%", "75%", "max"]:
            aspect_ratio_stats[stat] = round(float(desc_ar[stat]), 4)

    images_with_damage = int(img_df["has_damage"].sum()) if "has_damage" in img_df.columns else 0

    return {
        "class_statistics": class_stats,
        "object_count_distribution": obj_count_dist,
        "iqr_outlier_threshold": round(iqr_threshold, 2),
        "outliers_by_object_count": outliers_by_object_count,
        "outliers_by_bbox_area": outliers_by_bbox_area,
        "class_imbalance_ratio": class_imbalance_ratio,
        "dominant_class": dominant_class,
        "rarest_class": rarest_class,
        "annotation_density_percentiles": annotation_density_percentiles,
        "images_with_multiple_classes": images_with_multiple_classes,
        "images_with_3_plus_classes": images_with_3_plus_classes,
        "bbox_width_stats": bbox_width_stats,
        "bbox_height_stats": bbox_height_stats,
        "aspect_ratio_stats": aspect_ratio_stats,
        "total_images": int(len(img_df)),
        "total_annotations": int(len(obj_df)),
        "images_with_damage": images_with_damage,
        "images_without_damage": int(len(img_df)) - images_with_damage,
    }
