"""Reads offline BDA output metadata to report the full processing pipeline status.

No Spark is started here — only JSON/file reads.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import settings


def _read_json_safe(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except Exception:
        return None


def _file_info(p: Path) -> dict[str, Any]:
    if not p.is_file():
        return {"exists": False, "size_bytes": 0, "size_kb": 0}
    stat = p.stat()
    return {
        "exists": True,
        "size_bytes": stat.st_size,
        "size_kb": round(stat.st_size / 1024, 1),
    }


def get_processing_status() -> dict[str, Any]:
    """Return consolidated pipeline status from materialised BDA outputs."""
    base = settings.bda_output_path.parent  # bda/outputs/

    preprocessing = _read_json_safe(base / "processed" / "preprocessing_summary.json") or {}
    spark_summary = _read_json_safe(base / "spark" / "summary.json") or {}
    inspection_data = _read_json_safe(base / "inspection" / "dataset_inspection.json") or {}
    benchmark = _read_json_safe(base / "benchmark" / "pandas_vs_spark.json") or {}

    # Execution report (plain text)
    exec_report_path = base / "BDA_EXECUTION_REPORT.txt"
    execution_report_md = ""
    if exec_report_path.is_file():
        try:
            execution_report_md = exec_report_path.read_text(encoding="utf-8")
        except Exception:
            execution_report_md = ""

    # Output file status map
    output_files = {
        "dataset_summary": _file_info(base / "api" / "bda_dataset_summary.json"),
        "class_distribution": _file_info(base / "api" / "bda_class_distribution.json"),
        "top_images": _file_info(base / "api" / "bda_top_images.json"),
        "bbox_summary": _file_info(base / "api" / "bda_bbox_summary.json"),
        "benchmark": _file_info(base / "benchmark" / "pandas_vs_spark.json"),
        "inspection": _file_info(base / "inspection" / "dataset_inspection.json"),
        "inspection_report_md": _file_info(base / "inspection" / "dataset_inspection_report.txt"),
        "image_records_csv": _file_info(base / "processed" / "image_records.csv"),
        "image_records_parquet": _file_info(base / "processed" / "image_records.parquet"),
        "object_records_csv": _file_info(base / "processed" / "object_records.csv"),
        "object_records_parquet": _file_info(base / "processed" / "object_records.parquet"),
        "preprocessing_summary": _file_info(base / "processed" / "preprocessing_summary.json"),
        "preprocessing_errors": _file_info(base / "processed" / "preprocessing_errors.json"),
        "spark_summary": _file_info(base / "spark" / "summary.json"),
        "spark_sql_results": _file_info(base / "spark" / "spark_sql_results.txt"),
        "execution_report_md": _file_info(exec_report_path),
    }

    # Determine overall status of each stage
    def _stage_status(key: str) -> str:
        return "complete" if output_files.get(key, {}).get("exists") else "missing"

    pipeline_stages = [
        {
            "stage": "1. Data Ingestion",
            "description": "RDD2022 India Pascal VOC training set (precomputed snapshot; the raw dataset is not bundled)",
            "status": "complete",
            "detail": f"{inspection_data.get('total_images', preprocessing.get('image_records', 0))} training images found",
        },
        {
            "stage": "2. XML Parsing & Validation",
            "description": "Pascal VOC XML annotations parsed; malformed and empty XMLs detected",
            "status": "complete" if _stage_status("inspection") == "complete" else "missing",
            "detail": f"{inspection_data.get('total_annotations', 0)} annotations extracted; {inspection_data.get('empty_xml_count', len(inspection_data.get('empty_xml_files', [])))} empty XMLs (unannotated images)",
        },
        {
            "stage": "3. DataFrame Transformation",
            "description": "Structured image-level and object-level DataFrames built from parsed VOC data",
            "status": _stage_status("image_records_parquet"),
            "detail": f"image_records.parquet ({output_files['image_records_parquet']['size_kb']} KB), object_records.parquet ({output_files['object_records_parquet']['size_kb']} KB)",
        },
        {
            "stage": "4. CSV / Parquet Storage",
            "description": "DataFrames persisted in both CSV (human-readable) and Parquet (Spark-optimised) formats",
            "status": _stage_status("image_records_csv"),
            "detail": f"CSV: {output_files['image_records_csv']['size_kb']} KB images, {output_files['object_records_csv']['size_kb']} KB objects",
        },
        {
            "stage": "5. Apache Spark Processing",
            "description": f"PySpark {spark_summary.get('pyspark_version', 'N/A')}, Java {spark_summary.get('java_version', 'N/A')}, local[*] mode — Parquet loaded into DataFrames, temp views registered",
            "status": _stage_status("spark_summary"),
            "detail": f"Startup: {benchmark.get('spark_startup_seconds_separate', 'N/A')}s; Query: {benchmark.get('spark_query_seconds_after_cache', 'N/A')}s",
        },
        {
            "stage": "6. Spark SQL Analytics",
            "description": "Dataset summary, class distribution, top-images and bbox aggregation computed via Spark SQL",
            "status": _stage_status("spark_sql_results"),
            "detail": f"spark_sql_results.txt: {output_files['spark_sql_results']['size_kb']} KB",
        },
        {
            "stage": "7. API Output Materialisation",
            "description": "Analytical results written to JSON files consumed by FastAPI (no runtime Spark in requests)",
            "status": _stage_status("dataset_summary"),
            "detail": "bda_dataset_summary.json, bda_class_distribution.json, bda_top_images.json, bda_bbox_summary.json",
        },
        {
            "stage": "8. Pandas / Spark Benchmark",
            "description": "Equivalent workload run on both Pandas and Spark; timing and result equivalence recorded",
            "status": _stage_status("benchmark"),
            "detail": f"Parity: {benchmark.get('results_equivalent', False)}; Pandas: {benchmark.get('pandas_seconds_including_read', 'N/A')}s; Spark query: {benchmark.get('spark_query_seconds_after_cache', 'N/A')}s",
        },
    ]

    empty_xml_count = inspection_data.get(
        "empty_xml_count",
        len(inspection_data.get("empty_xml_files", [])),
    )

    return {
        "pipeline_stages": pipeline_stages,
        "output_files": output_files,
        "preprocessing": {
            "total_images": preprocessing.get("image_records", inspection_data.get("total_images", 0)),
            "total_objects": preprocessing.get("object_records", inspection_data.get("total_annotations", 0)),
            "images_with_damage": preprocessing.get("images_with_damage", 0),
            "images_without_damage": preprocessing.get("images_without_damage", 0),
            "errors": preprocessing.get("errors", 0),
        },
        "spark": {
            "pyspark_version": spark_summary.get("pyspark_version", "N/A"),
            "java_version": spark_summary.get("java_version", "N/A"),
            "master": spark_summary.get("master", "local[*]"),
            "startup_seconds": benchmark.get("spark_startup_seconds_separate"),
            "query_seconds": benchmark.get("spark_query_seconds_after_cache"),
            "pandas_seconds": benchmark.get("pandas_seconds_including_read"),
            "results_equivalent": benchmark.get("results_equivalent", False),
            "fairness_note": benchmark.get("fairness_note", ""),
        },
        "inspection": {
            "total_images": inspection_data.get("total_images", 0),
            "total_annotations": inspection_data.get("total_annotations", 0),
            "images_with_damage": inspection_data.get("images_with_damage", 0),
            "empty_xml_count": empty_xml_count,
            "generated_at": inspection_data.get("generated_at_utc"),
        },
        "execution_report_md": execution_report_md,
    }
