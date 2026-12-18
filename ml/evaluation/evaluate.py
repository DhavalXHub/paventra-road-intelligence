#!/usr/bin/env python3
"""
Reproducible evaluation of a YOLO road-damage checkpoint.

This repository does not contain any measured accuracy for its detector. This tool is how such
numbers are produced: it validates the dataset, runs Ultralytics validation and writes an
auditable JSON + Markdown report. It never fills in, estimates or defaults a metric - values it
could not measure are ``null``.

What a report records (so a number can be reproduced and challenged):
  * the checkpoint's SHA-256 (and whether it is the project's pinned checkpoint),
  * the dataset config's SHA-256, the split evaluated and its image / label counts,
  * every evaluation parameter (imgsz, conf, iou, device, batch),
  * Python / PyTorch / Ultralytics versions, platform and the git commit,
  * warnings, e.g. when the split is too small for the numbers to mean anything.

Example (needs a real RDD2022 validation split, which is NOT in the repository):

    python ml/evaluation/evaluate.py --weights ml/weights/rdd2022_yolov8n.pt \\
        --data path/to/rdd2022_india/data.yaml --split val --device cpu

Reports go to ``ml/evaluation/results/``. Commit a report only if you intend it as evidence.

Exit codes: 0 ok | 2 bad arguments or dataset | 3 weights missing | 4 split too small | 5 run failed
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DEFAULT_MIN_IMAGES = 50            # safety default, not a statistical rule; override with --min-images
SCHEMA_VERSION = 1

EXIT_OK, EXIT_BAD_INPUT, EXIT_NO_WEIGHTS, EXIT_TOO_SMALL, EXIT_RUN_FAILED = 0, 2, 3, 4, 5


class EvaluationError(Exception):
    """A problem with the inputs, carrying the process exit code to use."""

    def __init__(self, message: str, exit_code: int = EXIT_BAD_INPUT):
        super().__init__(message)
        self.exit_code = exit_code


# ── small helpers ─────────────────────────────────────────────────────────────

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def finite_or_none(value: Any, ndigits: int = 6) -> Optional[float]:
    """JSON-safe float: NaN / inf / non-numbers become ``None`` (never a made-up 0)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, ndigits) if math.isfinite(number) else None


def _load_yaml(path: Path) -> dict:
    import yaml  # PyYAML is a dependency of ultralytics

    with open(path, "r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise EvaluationError(f"{path} is not a YAML mapping")
    return data


def _class_names(cfg: dict) -> list[str]:
    names = cfg.get("names")
    if isinstance(names, dict):
        return [str(names[k]) for k in sorted(names, key=lambda k: int(k))]
    if isinstance(names, list):
        return [str(n) for n in names]
    raise EvaluationError("dataset config has no 'names' (list or index->name mapping)")


# ── dataset validation ────────────────────────────────────────────────────────

def resolve_split_dir(cfg: dict, yaml_path: Path, split: str) -> tuple[Path, Path]:
    """Return ``(dataset_root, images_dir)``.

    ``path`` may be relative (to the YAML file) or absolute. Generated configs carry an absolute
    path from the machine that made them (the shipped sample says ``D:/Paventra/...``), which may
    not exist here - or worse, may point at a *different checkout's* copy. So when the dataset
    sits next to the YAML and contains the requested split, that copy wins; otherwise the declared
    path is used.
    """
    if split not in cfg or not cfg[split]:
        raise EvaluationError(f"dataset config has no '{split}' entry")
    yaml_dir = yaml_path.resolve().parent
    split_rel = Path(str(cfg[split]))
    declared = Path(str(cfg.get("path", "."))).expanduser()
    declared = declared if declared.is_absolute() else (yaml_dir / declared).resolve()

    if split_rel.is_absolute():
        return declared, split_rel.resolve()
    if (yaml_dir / split_rel).is_dir():                 # dataset travels with its config
        root = yaml_dir
    elif (declared / split_rel).is_dir():
        root = declared
    else:
        root = yaml_dir                                  # nothing found: report the local, checkable location
    return root, (root / split_rel).resolve()


def _images_in(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return [p for p in directory.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES]


def _label_for(image: Path) -> Path:
    parts = list(image.parts)
    for i in range(len(parts) - 1, -1, -1):          # replace the last 'images' path component
        if parts[i] == "images":
            parts[i] = "labels"
            break
    return Path(*parts).with_suffix(".txt")


def validate_dataset(yaml_path: Path, split: str, min_images: int, allow_small: bool) -> dict:
    """Check the split exists, has labelled images, and is large enough. Returns a report section."""
    if not yaml_path.is_file():
        raise EvaluationError(f"dataset config not found: {yaml_path}")
    cfg = _load_yaml(yaml_path)
    names = _class_names(cfg)
    root, images_dir = resolve_split_dir(cfg, yaml_path, split)
    images = _images_in(images_dir)
    if not images:
        raise EvaluationError(
            f"the '{split}' split contains no images ({images_dir}). Download/prepare a real RDD2022 "
            "validation split first (see ml/dataset/prepare_rdd2022.py).", EXIT_TOO_SMALL,
        )
    labelled = sum(1 for img in images if _label_for(img).is_file())
    warnings: list[str] = []
    if labelled == 0:
        raise EvaluationError(f"none of the {len(images)} images has a label file next to it ({_label_for(images[0])})")
    if labelled < len(images):
        warnings.append(f"{len(images) - labelled} of {len(images)} images have no label file")
    if len(images) < min_images:
        message = (f"the '{split}' split has only {len(images)} images (< {min_images}); "
                   "metrics from so few images are not statistically meaningful")
        if not allow_small:
            raise EvaluationError(message + ". Use --allow-small-split to measure anyway.", EXIT_TOO_SMALL)
        warnings.append(message.capitalize() + " - do not quote them as the model's accuracy")
    return {
        "config_path": str(yaml_path),
        "config_sha256": sha256_file(yaml_path),
        "root": str(root),
        "split": split,
        "images_dir": str(images_dir),
        "image_count": len(images),
        "labelled_image_count": labelled,
        "class_names": names,
        "warnings": warnings,
    }


def resolved_config_copy(yaml_path: Path, dataset: dict, directory: Path) -> Path:
    """Write a copy of the config with ``path`` fixed to the resolved root (portable runs)."""
    import yaml

    cfg = _load_yaml(yaml_path)
    cfg["path"] = dataset["root"]
    out = directory / "resolved_data.yaml"
    out.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return out


# ── provenance ────────────────────────────────────────────────────────────────

def weights_info(weights: Path) -> dict:
    if not weights.is_file():
        raise EvaluationError(f"weights file not found: {weights}", EXIT_NO_WEIGHTS)
    digest = sha256_file(weights)
    try:
        from ml.weights.download_weights import EXPECTED_SHA256
    except Exception:                                  # pragma: no cover - defensive
        EXPECTED_SHA256 = None
    return {
        "path": str(weights),
        "sha256": digest,
        "size_bytes": weights.stat().st_size,
        "is_project_pinned_checkpoint": digest == EXPECTED_SHA256 if EXPECTED_SHA256 else None,
    }


def environment_info() -> dict:
    info: dict[str, Any] = {"python": platform.python_version(), "platform": platform.platform()}
    for module in ("ultralytics", "torch", "numpy", "cv2"):
        try:
            info[module] = __import__(module).__version__
        except Exception:
            info[module] = None
    return info


def git_info(root: Path = REPO_ROOT) -> dict:
    def run(*args: str) -> Optional[str]:
        try:
            out = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10, check=True)
            return out.stdout.strip()
        except Exception:
            return None

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain", "--", "ml", "backend/app/services/vision")
    return {"commit": commit, "model_code_dirty": bool(status) if status is not None else None}


# ── metrics extraction ────────────────────────────────────────────────────────

def extract_metrics(metrics: Any, class_names: list[str]) -> dict:
    """Pull numbers out of an Ultralytics ``DetMetrics`` object; anything missing stays ``None``."""
    box = getattr(metrics, "box", None)
    per_class = []
    maps = getattr(box, "maps", None)                  # per-class mAP50-95, indexed by class id
    if maps is not None:
        for idx, name in enumerate(class_names):
            try:
                value = maps[idx]
            except Exception:
                value = None
            per_class.append({"class_id": idx, "name": name, "map50_95": finite_or_none(value)})
    speed = getattr(metrics, "speed", None)
    return {
        "precision": finite_or_none(getattr(box, "mp", None)),
        "recall": finite_or_none(getattr(box, "mr", None)),
        "map50": finite_or_none(getattr(box, "map50", None)),
        "map50_95": finite_or_none(getattr(box, "map", None)),
        "per_class": per_class,
        "speed_ms_per_image": {k: finite_or_none(v) for k, v in speed.items()} if isinstance(speed, dict) else None,
    }


# ── report ────────────────────────────────────────────────────────────────────

def build_report(*, weights: dict, dataset: dict, parameters: dict, metrics: dict, argv: list[str],
                 environment: dict, git: dict, measured_at: Optional[datetime] = None) -> dict:
    warnings = list(dataset.get("warnings", []))
    if weights.get("is_project_pinned_checkpoint") is False:
        warnings.append("The checkpoint is not the project's pinned checkpoint; results describe a different model")
    return {
        "schema_version": SCHEMA_VERSION,
        "measured_at_utc": (measured_at or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "command": argv,
        "weights": weights,
        "dataset": {k: v for k, v in dataset.items() if k != "warnings"},
        "parameters": parameters,
        "environment": environment,
        "git": git,
        "metrics": metrics,
        "warnings": warnings,
        "interpretation": (
            "Measured only on the dataset split listed above, with the parameters listed above. "
            "It says nothing about other regions, cameras, lighting or the production data stream."
        ),
    }


def render_markdown(report: dict) -> str:
    m, d, w = report["metrics"], report["dataset"], report["weights"]
    fmt = lambda v: "n/a" if v is None else f"{v:.4f}"            # noqa: E731
    lines = [
        f"# Road-damage detector evaluation ({report['measured_at_utc']})", "",
        f"- **Checkpoint:** `{w['path']}`  \n  SHA-256 `{w['sha256']}` (pinned project checkpoint: {w['is_project_pinned_checkpoint']})",
        f"- **Dataset:** `{d['config_path']}` split `{d['split']}` - {d['image_count']} images "
        f"({d['labelled_image_count']} labelled); config SHA-256 `{d['config_sha256']}`",
        f"- **Parameters:** {json.dumps(report['parameters'], sort_keys=True)}",
        f"- **Git commit:** `{report['git'].get('commit')}` (model code modified: {report['git'].get('model_code_dirty')})",
        "", "## Metrics", "",
        "| Precision | Recall | mAP@50 | mAP@50-95 |", "|---|---|---|---|",
        f"| {fmt(m['precision'])} | {fmt(m['recall'])} | {fmt(m['map50'])} | {fmt(m['map50_95'])} |",
    ]
    if m["per_class"]:
        lines += ["", "| Class | mAP@50-95 |", "|---|---|"]
        lines += [f"| {c['name']} | {fmt(c['map50_95'])} |" for c in m["per_class"]]
    if report["warnings"]:
        lines += ["", "## Warnings", ""] + [f"- {w_}" for w_ in report["warnings"]]
    lines += ["", "## Interpretation", "", report["interpretation"], ""]
    return "\n".join(lines)


def write_report(report: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = report["measured_at_utc"].replace(":", "").replace("-", "")
    stem = f"{stamp}_{report['weights']['sha256'][:8]}_{report['dataset']['split']}"
    json_path, md_path = out_dir / f"{stem}.json", out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


# ── orchestration ─────────────────────────────────────────────────────────────

def run_evaluation(args: argparse.Namespace, argv: list[str], yolo_factory: Optional[Callable[[str], Any]] = None) -> dict:
    weights = weights_info(Path(args.weights))
    dataset = validate_dataset(Path(args.data), args.split, args.min_images, args.allow_small_split)
    parameters = {"imgsz": args.imgsz, "conf": args.conf, "iou": args.iou, "device": args.device, "batch": args.batch}

    if args.dry_run:
        print(f"Dry run OK: {dataset['image_count']} images in split '{args.split}', "
              f"{len(dataset['class_names'])} classes, weights sha256 {weights['sha256'][:12]}...")
        return {"dry_run": True, "weights": weights, "dataset": dataset}

    if yolo_factory is None:
        try:
            from ultralytics import YOLO as yolo_factory
        except ImportError as exc:
            raise EvaluationError(f"ultralytics is not installed: {exc}", EXIT_RUN_FAILED)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            data_yaml = resolved_config_copy(Path(args.data), dataset, Path(tmp))
            model = yolo_factory(str(args.weights))
            raw = model.val(data=str(data_yaml), split=args.split, imgsz=args.imgsz, conf=args.conf, iou=args.iou,
                            device=args.device, batch=args.batch, plots=False, verbose=False)
    except EvaluationError:
        raise
    except Exception as exc:
        raise EvaluationError(f"evaluation run failed: {exc}", EXIT_RUN_FAILED)

    report = build_report(
        weights=weights, dataset=dataset, parameters=parameters,
        metrics=extract_metrics(raw, dataset["class_names"]), argv=argv,
        environment=environment_info(), git=git_info(),
    )
    json_path, md_path = write_report(report, Path(args.out_dir))
    print(f"Wrote {json_path}\nWrote {md_path}")
    return report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Evaluate a YOLO road-damage checkpoint on a real, labelled split.")
    p.add_argument("--weights", default=str(REPO_ROOT / "ml" / "weights" / "rdd2022_yolov8n.pt"))
    p.add_argument("--data", required=True, help="Ultralytics dataset YAML (a real RDD2022 split)")
    p.add_argument("--split", default="val", choices=["val", "test", "train"], help="split to evaluate (default: val)")
    p.add_argument("--device", default="cpu")
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--conf", type=float, default=0.001, help="confidence floor used for mAP computation")
    p.add_argument("--iou", type=float, default=0.6, help="NMS IoU threshold")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--min-images", type=int, default=DEFAULT_MIN_IMAGES)
    p.add_argument("--allow-small-split", action="store_true", help="measure even if the split is below --min-images")
    p.add_argument("--out-dir", default=str(DEFAULT_RESULTS_DIR))
    p.add_argument("--dry-run", action="store_true", help="validate inputs and exit without running the model")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    try:
        run_evaluation(args, argv)
    except EvaluationError as exc:
        print(f"Evaluation aborted: {exc}", file=sys.stderr)
        return exc.exit_code
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
