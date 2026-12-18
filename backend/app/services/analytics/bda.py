"""Read-only access to offline RDD2022 BDA materializations."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from app.core.config import settings


class BdaOutputError(RuntimeError):
    """Raised when an offline BDA output is missing or invalid."""


def _read_json(filename: str) -> Any:
    path = settings.bda_output_path / filename
    if not path.is_file():
        raise BdaOutputError(f"BDA output is unavailable: {filename}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise BdaOutputError(f"BDA output is invalid: {filename}") from exc


def get_dataset_summary() -> dict[str, Any]:
    payload = _read_json("bda_dataset_summary.json")
    if payload.get("source_type") != "dataset_snapshot":
        raise BdaOutputError("BDA dataset summary has an unsupported source type")
    return payload


def get_class_distribution() -> list[dict[str, Any]]:
    payload = _read_json("bda_class_distribution.json")
    if not isinstance(payload, list):
        raise BdaOutputError("BDA class distribution must be a list")
    return payload


def get_top_images() -> list[dict[str, Any]]:
    payload = _read_json("bda_top_images.json")
    if not isinstance(payload, list):
        raise BdaOutputError("BDA top-image results must be a list")
    return payload


def get_bbox_summary() -> dict[str, Any]:
    payload = _read_json("bda_bbox_summary.json")
    if not isinstance(payload, dict):
        raise BdaOutputError("BDA bounding-box summary must be an object")
    return payload


def get_benchmark() -> dict[str, Any]:
    benchmark_path = settings.bda_output_path.parent / "benchmark" / "pandas_vs_spark.json"
    if not benchmark_path.is_file():
        raise BdaOutputError("BDA Pandas/Spark benchmark is unavailable")
    try:
        with benchmark_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise BdaOutputError("BDA Pandas/Spark benchmark is invalid") from exc
    if not isinstance(payload, dict) or "results_equivalent" not in payload:
        raise BdaOutputError("BDA Pandas/Spark benchmark has an invalid shape")
    return payload


def get_dataset_inspection() -> dict[str, Any]:
    path = settings.bda_output_path.parent / "inspection" / "dataset_inspection.json"
    if not path.is_file():
        raise BdaOutputError("BDA dataset inspection report is unavailable")
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if "empty_xml_files" in data and isinstance(data["empty_xml_files"], list):
            data["empty_xml_count"] = len(data["empty_xml_files"])
            data["empty_xml_files_sample"] = data["empty_xml_files"][:15]
            del data["empty_xml_files"]
        if "total_images" not in data and "train_image_count" in data:
            data["total_images"] = data["train_image_count"]
        if "total_annotations" not in data and "total_object_annotations" in data:
            data["total_annotations"] = data["total_object_annotations"]
        return data
    except (OSError, json.JSONDecodeError) as exc:
        raise BdaOutputError("BDA dataset inspection report is invalid") from exc


def get_preprocessing_summary() -> dict[str, Any]:
    path = settings.bda_output_path.parent / "processed" / "preprocessing_summary.json"
    if not path.is_file():
        raise BdaOutputError("BDA preprocessing summary is unavailable")
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise BdaOutputError("BDA preprocessing summary is invalid") from exc


# In-memory DataFrame cache for explorer queries
_DF_CACHE: dict[str, Any] = {}


def _get_cached_df(record_type: str = "images"):
    import pandas as pd
    if record_type not in _DF_CACHE:
        processed_dir = settings.bda_output_path.parent / "processed"
        file_name = "image_records.parquet" if record_type == "images" else "object_records.parquet"
        file_path = processed_dir / file_name
        if not file_path.is_file():
            csv_path = processed_dir / file_name.replace(".parquet", ".csv")
            if not csv_path.is_file():
                raise BdaOutputError(f"Processed records not found: {file_name}")
            _DF_CACHE[record_type] = pd.read_csv(csv_path)
        else:
            _DF_CACHE[record_type] = pd.read_parquet(file_path)
    return _DF_CACHE[record_type]


def get_records(
    record_type: str = "images",
    page: int = 1,
    page_size: int = 20,
    damage_class: str | None = None,
    min_objects: int | None = None,
    has_damage: bool | None = None,
    search: str | None = None,
    sort_by: str | None = None,
    sort_desc: bool = True,
) -> dict[str, Any]:
    df = _get_cached_df(record_type).copy()

    if search:
        search_lower = search.strip().lower()
        if record_type == "images":
            mask = df["filename"].str.lower().str.contains(search_lower, na=False) | \
                   df["image_id"].str.lower().str.contains(search_lower, na=False)
        else:
            mask = df["filename"].str.lower().str.contains(search_lower, na=False) | \
                   df["damage_class"].str.lower().str.contains(search_lower, na=False) | \
                   df["image_id"].str.lower().str.contains(search_lower, na=False)
        df = df[mask]

    if damage_class:
        if record_type == "objects":
            df = df[df["damage_class"] == damage_class]
        elif record_type == "images":
            obj_df = _get_cached_df("objects")
            matching_ids = set(obj_df[obj_df["damage_class"] == damage_class]["image_id"])
            df = df[df["image_id"].isin(matching_ids)]

    if min_objects is not None and "object_count" in df.columns:
        df = df[df["object_count"] >= min_objects]

    if has_damage is not None and "has_damage" in df.columns:
        df = df[df["has_damage"] == has_damage]

    if sort_by and sort_by in df.columns:
        df = df.sort_values(by=sort_by, ascending=not sort_desc)
    else:
        if record_type == "images" and "object_count" in df.columns:
            df = df.sort_values(by=["object_count", "image_id"], ascending=[False, True])
        elif record_type == "objects" and "bbox_area" in df.columns:
            df = df.sort_values(by="bbox_area", ascending=False)

    total = len(df)
    page_size = max(1, min(100, page_size))
    total_pages = max(1, math.ceil(total / page_size))
    page = max(1, min(page, total_pages))
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size

    slice_df = df.iloc[start_idx:end_idx].fillna("")
    items = slice_df.to_dict(orient="records")

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "record_type": record_type,
    }


def get_image_detail(image_filename_or_id: str) -> dict[str, Any]:
    """Retrieves full image metadata and all bounding boxes for image inspection overlay."""
    img_df = _get_cached_df("images")
    clean = image_filename_or_id.strip()

    row = img_df[(img_df["filename"] == clean) | (img_df["image_id"] == clean)]
    if row.empty:
        stem = Path(clean).stem
        row = img_df[img_df["image_id"] == stem]

    if row.empty:
        raise BdaOutputError(f"Image not found in dataset: {image_filename_or_id}")

    img_meta = row.iloc[0].to_dict()
    image_id = img_meta["image_id"]

    obj_df = _get_cached_df("objects")
    annos = obj_df[obj_df["image_id"] == image_id].to_dict(orient="records")

    return {
        "image_id": image_id,
        "filename": str(img_meta.get("filename", f"{image_id}.jpg")),
        "width": int(img_meta.get("width", 720)),
        "height": int(img_meta.get("height", 720)),
        "depth": int(img_meta.get("depth", 3)),
        "has_damage": bool(img_meta.get("has_damage", False)),
        "object_count": int(img_meta.get("object_count", len(annos))),
        "annotations": annos,
    }


def get_image_file_path(filename: str) -> Path:
    """Safely validates and resolves the disk path to a training image."""
    clean_name = Path(filename).name
    if not re.match(r"^India_\d+\.jpg$", clean_name, re.IGNORECASE):
        raise BdaOutputError("Invalid image filename format")

    images_dir = settings.bda_output_path.parent.parent / "dataset" / "raw" / "India" / "train" / "images"
    target = (images_dir / clean_name).resolve()

    if not str(target).startswith(str(images_dir.resolve())):
        raise BdaOutputError("Unauthorized file path access")

    if not target.is_file():
        raise BdaOutputError(f"Image file not found on disk: {clean_name}")

    return target


def export_records_csv(
    record_type: str = "images",
    damage_class: str | None = None,
    search: str | None = None,
    limit: int = 5000,
) -> str:
    """Exports filtered dataset records as CSV string."""
    df = _get_cached_df(record_type).copy()

    if search:
        search_lower = search.strip().lower()
        mask = df["filename"].str.lower().str.contains(search_lower, na=False)
        df = df[mask]

    if damage_class:
        if record_type == "objects":
            df = df[df["damage_class"] == damage_class]
        elif record_type == "images":
            obj_df = _get_cached_df("objects")
            matching_ids = set(obj_df[obj_df["damage_class"] == damage_class]["image_id"])
            df = df[df["image_id"].isin(matching_ids)]

    export_df = df.head(limit)
    return export_df.to_csv(index=False)
