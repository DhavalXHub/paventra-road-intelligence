"""Evaluation workflow: validation, provenance and honesty (no real model is run)."""
import hashlib
import json
import math
import types
from pathlib import Path

import pytest

from ml.evaluation import evaluate as ev


def _dataset(tmp_path: Path, n_images=3, labelled=True, split="val", absolute_path_missing=False) -> Path:
    root = tmp_path / "ds"
    (root / "images" / split).mkdir(parents=True)
    (root / "labels" / split).mkdir(parents=True)
    for i in range(n_images):
        (root / "images" / split / f"img_{i}.jpg").write_bytes(b"\xff\xd8fake")
        if labelled:
            (root / "labels" / split / f"img_{i}.txt").write_text("3 0.5 0.5 0.2 0.2\n")
    path_value = "Z:/some/other/machine/ds" if absolute_path_missing else "."
    cfg = root / "data.yaml"
    cfg.write_text(f"path: {path_value}\ntrain: images/train\nval: images/val\ntest: images/test\n"
                   "names:\n  0: D00\n  1: D10\n  2: D20\n  3: D40\n", encoding="utf-8")
    return cfg


def _weights(tmp_path: Path, content=b"fake-weights") -> Path:
    path = tmp_path / "model.pt"
    path.write_bytes(content)
    return path


class _FakeMetrics:
    def __init__(self, **kw):
        self.box = types.SimpleNamespace(mp=kw.get("mp", 0.5), mr=kw.get("mr", 0.4), map50=kw.get("map50", 0.3),
                                         map=kw.get("map", 0.2), maps=kw.get("maps", [0.1, 0.2, 0.3, 0.4]))
        self.speed = kw.get("speed", {"preprocess": 1.0, "inference": 40.0, "postprocess": 2.0})


class _FakeYOLO:
    seen = {}

    def __init__(self, weights):
        _FakeYOLO.seen["weights"] = weights

    def val(self, **kwargs):
        _FakeYOLO.seen["val"] = kwargs
        _FakeYOLO.seen["resolved_yaml"] = Path(kwargs["data"]).read_text(encoding="utf-8")
        return _FakeMetrics()


def _args(tmp_path, cfg, weights, extra=()):
    return ev.build_parser().parse_args(["--weights", str(weights), "--data", str(cfg), "--out-dir", str(tmp_path / "out"), *extra])


# ── pure helpers ──────────────────────────────────────────────────────────────

def test_finite_or_none_never_invents_a_number():
    assert ev.finite_or_none(0.123456789) == 0.123457
    for bad in (math.nan, math.inf, -math.inf, None, "abc", object()):
        assert ev.finite_or_none(bad) is None


def test_extract_metrics_keeps_missing_values_null():
    class Empty:
        box = types.SimpleNamespace(mp=float("nan"), mr=None, map50="n/a", map=None)
        speed = None
    m = ev.extract_metrics(Empty(), ["a", "b"])
    assert m["precision"] is None and m["recall"] is None and m["map50"] is None and m["map50_95"] is None
    assert m["per_class"] == [] and m["speed_ms_per_image"] is None


def test_extract_metrics_reads_per_class_values():
    m = ev.extract_metrics(_FakeMetrics(), ["D00", "D10", "D20", "D40"])
    assert [c["map50_95"] for c in m["per_class"]] == [0.1, 0.2, 0.3, 0.4]
    assert m["precision"] == 0.5 and m["speed_ms_per_image"]["inference"] == 40.0


# ── dataset validation ────────────────────────────────────────────────────────

def test_absolute_path_from_another_machine_falls_back_to_the_config_folder(tmp_path):
    cfg = _dataset(tmp_path, n_images=60, absolute_path_missing=True)
    info = ev.validate_dataset(cfg, "val", min_images=50, allow_small=False)
    assert info["image_count"] == 60 and Path(info["root"]) == cfg.parent.resolve()


def test_dataset_next_to_the_config_wins_over_an_existing_declared_absolute_path(tmp_path):
    """Guards against silently evaluating another checkout's copy of the data."""
    other_checkout = tmp_path / "other_checkout" / "ds"
    (other_checkout / "images" / "val").mkdir(parents=True)
    (other_checkout / "images" / "val" / "stray.jpg").write_bytes(b"x")          # exists, but must NOT be used
    cfg = _dataset(tmp_path, n_images=60)
    cfg.write_text(cfg.read_text().replace("path: .", f"path: {other_checkout.as_posix()}"), encoding="utf-8")
    info = ev.validate_dataset(cfg, "val", min_images=50, allow_small=False)
    assert info["image_count"] == 60 and Path(info["root"]) == cfg.parent.resolve()


def test_declared_absolute_path_is_used_when_nothing_sits_next_to_the_config(tmp_path):
    data = tmp_path / "data_root"
    (data / "images" / "val").mkdir(parents=True)
    (data / "labels" / "val").mkdir(parents=True)
    for i in range(60):
        (data / "images" / "val" / f"{i}.jpg").write_bytes(b"x")
        (data / "labels" / "val" / f"{i}.txt").write_text("0 0.5 0.5 0.1 0.1\n")
    configs = tmp_path / "configs"
    configs.mkdir()
    cfg = configs / "data.yaml"
    cfg.write_text(f"path: {data.as_posix()}\nval: images/val\nnames:\n  0: D00\n", encoding="utf-8")
    info = ev.validate_dataset(cfg, "val", min_images=50, allow_small=False)
    assert info["image_count"] == 60 and Path(info["root"]) == data.resolve()


def test_empty_or_missing_split_is_refused(tmp_path):
    cfg = _dataset(tmp_path, n_images=0)
    with pytest.raises(ev.EvaluationError) as e:
        ev.validate_dataset(cfg, "val", 50, False)
    assert e.value.exit_code == ev.EXIT_TOO_SMALL
    with pytest.raises(ev.EvaluationError):
        ev.validate_dataset(cfg, "nonexistent", 50, False)


def test_split_without_labels_is_refused(tmp_path):
    with pytest.raises(ev.EvaluationError, match="label file"):
        ev.validate_dataset(_dataset(tmp_path, n_images=60, labelled=False), "val", 50, False)


def test_small_split_needs_an_explicit_override_and_is_flagged(tmp_path):
    cfg = _dataset(tmp_path, n_images=5)
    with pytest.raises(ev.EvaluationError) as e:
        ev.validate_dataset(cfg, "val", 50, False)
    assert e.value.exit_code == ev.EXIT_TOO_SMALL and "not statistically meaningful" in str(e.value)
    info = ev.validate_dataset(cfg, "val", 50, True)
    assert any("do not quote" in w for w in info["warnings"])


def test_shipped_synthetic_sample_cannot_be_evaluated_by_accident():
    """The repo's 10-image sample has no val split - the tool must refuse, not print numbers."""
    sample = Path(__file__).resolve().parents[2] / "ml" / "dataset" / "synthetic_samples" / "data.yaml"
    with pytest.raises(ev.EvaluationError):
        ev.validate_dataset(sample, "val", 50, True)


# ── full run with a fake model ────────────────────────────────────────────────

def test_report_contains_provenance_and_the_measured_numbers_only(tmp_path):
    cfg = _dataset(tmp_path, n_images=3)
    weights = _weights(tmp_path)
    args = _args(tmp_path, cfg, weights, ["--min-images", "1", "--device", "cpu"])
    report = ev.run_evaluation(args, ["--x"], yolo_factory=_FakeYOLO)

    assert report["weights"]["sha256"] == hashlib.sha256(b"fake-weights").hexdigest()
    assert report["weights"]["is_project_pinned_checkpoint"] is False
    assert any("not the project's pinned checkpoint" in w for w in report["warnings"])
    assert report["dataset"]["image_count"] == 3 and report["dataset"]["split"] == "val"
    assert report["metrics"]["map50"] == 0.3 and report["metrics"]["precision"] == 0.5
    assert report["parameters"]["device"] == "cpu" and report["environment"]["python"]
    import yaml
    assert _FakeYOLO.seen["val"]["split"] == "val"
    assert Path(yaml.safe_load(_FakeYOLO.seen["resolved_yaml"])["path"]) == cfg.parent.resolve()   # portable path

    files = sorted((tmp_path / "out").glob("*"))
    assert [f.suffix for f in files] == [".json", ".md"]
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["schema_version"] == 1 and saved["metrics"]["map50_95"] == 0.2
    assert "Precision" in files[1].read_text(encoding="utf-8")


def test_markdown_shows_n_a_for_unmeasured_values(tmp_path):
    cfg = _dataset(tmp_path, n_images=3)
    weights = _weights(tmp_path)

    class Blank:
        def __init__(self, w): ...
        def val(self, **kw):
            return types.SimpleNamespace(box=types.SimpleNamespace(mp=None, mr=None, map50=None, map=None, maps=None), speed=None)

    report = ev.run_evaluation(_args(tmp_path, cfg, weights, ["--min-images", "1"]), [], yolo_factory=Blank)
    assert report["metrics"]["precision"] is None
    assert "n/a" in ev.render_markdown(report)


def test_dry_run_validates_without_running_the_model(tmp_path):
    cfg = _dataset(tmp_path, n_images=3)
    weights = _weights(tmp_path)
    called = []
    out = ev.run_evaluation(_args(tmp_path, cfg, weights, ["--min-images", "1", "--dry-run"]), [],
                            yolo_factory=lambda w: called.append(w))
    assert out["dry_run"] is True and called == [] and not (tmp_path / "out").exists()


# ── CLI exit codes ────────────────────────────────────────────────────────────

def test_cli_exit_codes(tmp_path, capsys):
    cfg = _dataset(tmp_path, n_images=3)
    weights = _weights(tmp_path)
    base = ["--out-dir", str(tmp_path / "out")]
    assert ev.main(["--weights", str(tmp_path / "missing.pt"), "--data", str(cfg), *base]) == ev.EXIT_NO_WEIGHTS
    assert ev.main(["--weights", str(weights), "--data", str(tmp_path / "nope.yaml"), *base]) == ev.EXIT_BAD_INPUT
    assert ev.main(["--weights", str(weights), "--data", str(cfg), *base]) == ev.EXIT_TOO_SMALL        # 3 < 50 images
    assert ev.main(["--weights", str(weights), "--data", str(cfg), "--min-images", "1", "--dry-run", *base]) == ev.EXIT_OK
    assert "aborted" in capsys.readouterr().err


def test_a_model_failure_is_reported_not_swallowed(tmp_path):
    cfg = _dataset(tmp_path, n_images=3)
    weights = _weights(tmp_path)

    class Boom:
        def __init__(self, w): ...
        def val(self, **kw):
            raise RuntimeError("CUDA out of memory")

    with pytest.raises(ev.EvaluationError, match="out of memory") as e:
        ev.run_evaluation(_args(tmp_path, cfg, weights, ["--min-images", "1"]), [], yolo_factory=Boom)
    assert e.value.exit_code == ev.EXIT_RUN_FAILED
    assert not (tmp_path / "out").exists()                 # no partial report on failure


def test_the_tool_contains_no_hard_coded_metric_values():
    source = Path(ev.__file__).read_text(encoding="utf-8")
    import re
    assert not re.search(r"(?i)(map50|precision|recall)\w*\s*[=:]\s*0?\.\d{2,}", source)
