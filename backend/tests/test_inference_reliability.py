"""Road-damage inference engine behaviour, exercised with a fake YOLO model (no weights needed)."""
import hashlib
import sys
import types

import cv2
import numpy as np
import pytest

from ml.inference.detector import (
    LOAD_RETRY_SECONDS,
    SENSITIVE_PASS_CONF,
    RoadDamageInferenceEngine,
    calibrate_sensitive_confidence,
)
from ml.weights import download_weights as dw


# ── fakes shaped like Ultralytics results ─────────────────────────────────────

class _Scalar:
    def __init__(self, v):
        self._v = v

    def item(self):
        return self._v


class _Box:
    def __init__(self, cls_id, conf, xyxy):
        self.cls, self.conf = _Scalar(cls_id), _Scalar(conf)
        self.xyxy = [types.SimpleNamespace(tolist=lambda xyxy=xyxy: list(xyxy))]


class _Result:
    def __init__(self, boxes):
        self.boxes = boxes

    def plot(self):
        return np.zeros((4, 4, 3), dtype=np.uint8)


class _FakeModel:
    """Returns ``plan[conf]`` boxes depending on the confidence threshold requested."""

    def __init__(self, high=(), low=(), raises=False):
        self.high, self.low, self.raises = list(high), list(low), raises
        self.calls: list[float] = []

    def __call__(self, image_path, conf, device, verbose):
        self.calls.append(conf)
        if self.raises:
            raise RuntimeError("cuda out of memory")
        boxes = self.high if conf > SENSITIVE_PASS_CONF else self.low
        return [_Result(boxes)]


@pytest.fixture
def image(tmp_path):
    path = tmp_path / "road.jpg"
    cv2.imwrite(str(path), np.full((100, 200, 3), 120, dtype=np.uint8))      # 200 x 100
    return str(path)


def _engine(model):
    engine = RoadDamageInferenceEngine(weights_path=None, conf_threshold=0.2)
    engine._model = model
    engine._load_attempted = True
    return engine


# ── detection handling ────────────────────────────────────────────────────────

def test_primary_pass_normalises_boxes_and_keeps_raw_confidence(image):
    model = _FakeModel(high=[_Box(3, 0.83, (20, 10, 100, 60))])
    result = _engine(model).infer(image)
    d = result.detections[0]
    assert d.damage_type == "pothole" and d.class_code == "D40"
    assert d.bbox_xyxy == [0.1, 0.1, 0.5, 0.6]                 # divided by width 200 / height 100
    assert d.confidence == d.raw_confidence == 0.83 and d.sensitive_pass is False
    assert model.calls == [0.2]                                 # no second pass needed
    assert result.severity_assessment is not None and result.error is None


def test_sensitive_second_pass_is_flagged_and_keeps_the_models_own_number(image):
    model = _FakeModel(high=[], low=[_Box(0, 0.05, (0, 0, 100, 50))])
    result = _engine(model).infer(image)
    d = result.detections[0]
    assert model.calls == [0.2, SENSITIVE_PASS_CONF]
    assert d.sensitive_pass is True and d.raw_confidence == 0.05
    assert d.confidence == calibrate_sensitive_confidence(0.05) != d.raw_confidence
    assert 0.35 <= d.confidence <= 0.65
    assert result.severity_assessment.review_required and result.severity_assessment.provisional


def test_no_second_pass_when_the_threshold_is_already_at_the_floor(image):
    model = _FakeModel(high=[], low=[_Box(0, 0.05, (0, 0, 10, 10))])
    engine = _engine(model)
    engine.conf_threshold = SENSITIVE_PASS_CONF
    d = engine.infer(image).detections[0]
    assert model.calls == [SENSITIVE_PASS_CONF]                 # a single pass
    assert d.sensitive_pass is False and d.confidence == d.raw_confidence == 0.05   # nothing re-mapped


def test_nothing_found_is_an_honest_empty_result(image):
    result = _engine(_FakeModel()).infer(image)
    assert result.detections == [] and result.severity_assessment is None and result.error is None


def test_unknown_class_ids_do_not_crash(image):
    result = _engine(_FakeModel(high=[_Box(9, 0.9, (0, 0, 10, 10))])).infer(image)
    assert result.detections[0].damage_type == "other" and result.detections[0].class_code == "D09"


def test_calibration_is_monotonic_and_bounded():
    xs = [i / 100 for i in range(2, 20)]
    ys = [calibrate_sensitive_confidence(x) for x in xs]
    assert ys == sorted(ys) and min(ys) >= 0.35 and max(ys) <= 0.65


# ── failure handling ──────────────────────────────────────────────────────────

def test_bad_inputs_return_errors_instead_of_raising(tmp_path, image):
    engine = _engine(_FakeModel())
    assert "File not found" in engine.infer(str(tmp_path / "missing.jpg")).error
    junk = tmp_path / "junk.jpg"
    junk.write_bytes(b"not an image at all")
    assert "corrupt" in engine.infer(str(junk)).error.lower()
    tiny = tmp_path / "tiny.jpg"
    cv2.imwrite(str(tiny), np.zeros((5, 5, 3), dtype=np.uint8))
    assert "too small" in engine.infer(str(tiny)).error


def test_model_exceptions_are_reported_not_propagated(image):
    result = _engine(_FakeModel(raises=True)).infer(image)
    assert result.error and "out of memory" in result.error and result.detections == []


# ── weights loading: retry after a transient failure ──────────────────────────

def test_failed_load_is_retried_only_after_the_cool_down(tmp_path, monkeypatch):
    weights = tmp_path / "w.pt"
    weights.write_bytes(b"x")
    attempts = {"n": 0}

    class FakeYOLO:
        def __init__(self, path):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise OSError("disk hiccup")

    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=FakeYOLO))
    clock = {"t": 1000.0}
    monkeypatch.setattr("ml.inference.detector.time.monotonic", lambda: clock["t"])

    engine = RoadDamageInferenceEngine(weights_path=str(weights))
    assert engine.is_available() is False and attempts["n"] == 1 and "disk hiccup" in engine._load_error
    clock["t"] += LOAD_RETRY_SECONDS - 1
    assert engine.is_available() is False and attempts["n"] == 1        # still cooling down: no reload storm
    clock["t"] += 2
    assert engine.is_available() is True and attempts["n"] == 2         # healed without a restart
    assert engine._load_error is None
    assert engine.is_available() is True and attempts["n"] == 2         # loaded once, never again


def test_machine_specific_weight_paths_are_gone():
    source = open(sys.modules[RoadDamageInferenceEngine.__module__].__file__, encoding="utf-8").read()
    assert "d:/Paventra" not in source.replace("D:/Paventra", "d:/Paventra")


# ── weights download integrity ────────────────────────────────────────────────

def test_sha256_helper_and_expected_digest(tmp_path, monkeypatch):
    f = tmp_path / "f.bin"
    f.write_bytes(b"hello")
    assert dw.sha256_of(f) == hashlib.sha256(b"hello").hexdigest()
    monkeypatch.delenv("PAVENTRA_WEIGHTS_SHA256", raising=False)
    assert dw.expected_digest() == dw.EXPECTED_SHA256
    monkeypatch.setenv("PAVENTRA_WEIGHTS_SHA256", "ABC123")
    assert dw.expected_digest() == "abc123"


def _fake_hub(monkeypatch, content: bytes, tmp_path):
    cached = tmp_path / "cached.pt"
    cached.write_bytes(content)
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(hf_hub_download=lambda **kw: str(cached)))


def test_download_with_a_wrong_digest_is_refused_and_nothing_is_installed(tmp_path, monkeypatch):
    _fake_hub(monkeypatch, b"tampered" * 200_000, tmp_path)
    target = tmp_path / "weights"
    target.mkdir()
    assert dw.download_rdd_weights(target_dir=target) is None
    assert not (target / dw.TARGET_NAME).exists()


def test_download_with_the_pinned_digest_is_installed(tmp_path, monkeypatch):
    payload = b"genuine-checkpoint" * 100_000
    _fake_hub(monkeypatch, payload, tmp_path)
    monkeypatch.setenv("PAVENTRA_WEIGHTS_SHA256", hashlib.sha256(payload).hexdigest())
    target = tmp_path / "weights"
    target.mkdir()
    out = dw.download_rdd_weights(target_dir=target)
    assert out and (target / dw.TARGET_NAME).read_bytes() == payload


def test_unverified_override_is_explicit(tmp_path, monkeypatch):
    _fake_hub(monkeypatch, b"other-model" * 200_000, tmp_path)
    target = tmp_path / "weights"
    target.mkdir()
    assert dw.download_rdd_weights(allow_unverified=True, target_dir=target)


# ── weights already on disk are verified too ─────────────────────────────────

def test_existing_weights_with_the_wrong_digest_are_refused_and_left_alone(tmp_path):
    target = tmp_path / dw.TARGET_NAME
    target.write_bytes(b"not-the-pinned-checkpoint" * 100_000)
    assert dw.download_rdd_weights(target_dir=tmp_path) is None
    assert target.exists(), "a refused file must not be deleted or replaced"


def test_existing_weights_with_the_pinned_digest_are_accepted(tmp_path, monkeypatch):
    payload = b"genuine-checkpoint" * 100_000
    (tmp_path / dw.TARGET_NAME).write_bytes(payload)
    monkeypatch.setenv("PAVENTRA_WEIGHTS_SHA256", hashlib.sha256(payload).hexdigest())
    assert dw.download_rdd_weights(target_dir=tmp_path) == str(tmp_path / dw.TARGET_NAME)


def test_existing_unverified_weights_need_the_explicit_override(tmp_path):
    (tmp_path / dw.TARGET_NAME).write_bytes(b"own-model" * 200_000)
    assert dw.download_rdd_weights(target_dir=tmp_path) is None
    assert dw.download_rdd_weights(allow_unverified=True, target_dir=tmp_path)


def test_detector_refuses_default_location_weights_that_do_not_match(tmp_path, monkeypatch):
    f = tmp_path / "w.pt"
    f.write_bytes(b"tampered" * 200_000)
    monkeypatch.delenv("PAVENTRA_WEIGHTS_SHA256", raising=False)
    assert RoadDamageInferenceEngine._digest_ok(f) is False
    monkeypatch.setenv("PAVENTRA_WEIGHTS_SHA256", hashlib.sha256(f.read_bytes()).hexdigest())
    assert RoadDamageInferenceEngine._digest_ok(f) is True
