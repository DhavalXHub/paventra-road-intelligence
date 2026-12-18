"""
Paventra Road Damage Inference Detector.
Encapsulates Ultralytics YOLOv8 inference for Road Damage Detection (RDD).

Supported Classes (standard RDD2022 taxonomy):
  0: D00 - longitudinal_crack (crack)
  1: D10 - transverse_crack (crack)
  2: D20 - alligator_crack (crack)
  3: D40 - pothole (pothole)
"""
import os
import time
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

import cv2
import numpy as np

from ml.inference.severity import estimate_damage_severity, SeverityAssessment

logger = logging.getLogger(__name__)

# Standard RDD2022 class mapping
RDD_CLASS_MAP: Dict[int, tuple[str, str, str]] = {
    0: ("D00", "longitudinal_crack", "crack"),
    1: ("D10", "transverse_crack", "crack"),
    2: ("D20", "alligator_crack", "crack"),
    3: ("D40", "pothole", "pothole"),
}


SENSITIVE_PASS_CONF = 0.02          # confidence floor of the adaptive second pass
LOAD_RETRY_SECONDS = 60.0           # after a failed weights load, try again no sooner than this


def calibrate_sensitive_confidence(raw: float) -> float:
    """Map a raw confidence from the low-threshold pass into the provisional band [0.35, 0.65].

    This is a *presentation heuristic*, not a probability calibration: the model never claimed
    this confidence. Detections that went through it are always flagged (``sensitive_pass``) and
    keep their ``raw_confidence`` so reviewers can see what the model actually reported.
    """
    return round(min(0.65, max(raw, 0.35 + (raw - SENSITIVE_PASS_CONF) * 3.0)), 4)


@dataclass
class Detection:
    class_id: int
    class_code: str
    damage_category: str
    damage_type: str
    confidence: float                       # value used downstream (calibrated for the sensitive pass)
    bbox_xyxy: List[float]                  # normalized [x1, y1, x2, y2]
    raw_confidence: Optional[float] = None  # what the model actually reported
    sensitive_pass: bool = False            # True when found only by the low-threshold second pass


@dataclass
class InferenceResult:
    detections: List[Detection] = field(default_factory=list)
    inference_ms: float = 0.0
    model_available: bool = True
    error: Optional[str] = None
    annotated_image: Optional[np.ndarray] = None
    image_width: int = 0
    image_height: int = 0
    severity_assessment: Optional[SeverityAssessment] = None

    @property
    def best_detection(self) -> Optional[Detection]:
        if not self.detections:
            return None
        return max(self.detections, key=lambda d: d.confidence)

    @property
    def primary_damage_type(self) -> str:
        bd = self.best_detection
        return bd.damage_type if bd else "unknown"

    @property
    def max_confidence(self) -> Optional[float]:
        bd = self.best_detection
        return bd.confidence if bd else None


class RoadDamageInferenceEngine:
    """Loads YOLO road damage weights and performs structured inference."""

    def __init__(self, weights_path: Optional[str] = None, device: str = "cpu", conf_threshold: float = 0.20):
        self.weights_path = weights_path
        self.device = device
        self.conf_threshold = conf_threshold
        self._model = None
        self._load_attempted = False
        self._load_failed_at: Optional[float] = None
        self.load_retry_seconds = LOAD_RETRY_SECONDS
        self._load_error: Optional[str] = None

    def _find_weights(self) -> Optional[str]:
        if self.weights_path and os.path.exists(self.weights_path):
            return self.weights_path

        # Candidate paths to locate weights (no machine-specific absolute paths)
        candidates = [
            Path(__file__).resolve().parent.parent / "weights" / "rdd2022_yolov8n.pt",
            Path("ml/weights/rdd2022_yolov8n.pt"),
            Path("../ml/weights/rdd2022_yolov8n.pt"),
        ]
        for c in candidates:
            if c.exists():
                # A .pt file is a pickle, so a file in a default location must match the pinned digest before
                # it is loaded. A path the operator sets explicitly (MODEL_WEIGHTS_PATH) is their own choice.
                if self._digest_ok(c):
                    return str(c)
                return None

        try:
            from ml.weights.download_weights import download_rdd_weights
            downloaded = download_rdd_weights()
            if downloaded and os.path.exists(downloaded):
                return downloaded
        except Exception as e:
            logger.warning(f"Could not automatically download weights: {e}")
        return None

    @staticmethod
    def _digest_ok(path: Path) -> bool:
        try:
            from ml.weights.download_weights import expected_digest, sha256_of
            digest, want = sha256_of(path), expected_digest()
        except Exception as e:  # cannot verify -> do not load
            logger.error(f"Could not verify the model weights at {path}: {e}")
            return False
        if digest != want:
            logger.error(
                f"Refusing the model weights at {path}: SHA-256 {digest} does not match the pinned {want}. "
                "Replace the file, set PAVENTRA_WEIGHTS_SHA256 if the checkpoint is intended, or set "
                "MODEL_WEIGHTS_PATH to use a checkpoint of your own."
            )
            return False
        return True

    def _may_retry_load(self) -> bool:
        """A failed load is retried after a cool-down, so a transient problem (network blip while
        fetching weights, file still being copied) heals without restarting the server."""
        if not self._load_attempted:
            return True
        if self._model is not None or self._load_failed_at is None:
            return False
        return (time.monotonic() - self._load_failed_at) >= self.load_retry_seconds

    def load_model(self) -> bool:
        if self._model is not None:
            return True
        if not self._may_retry_load():
            return False
        self._load_attempted = True

        weights_file = self._find_weights()
        if not weights_file:
            self._load_error = "Model weights not found. Please provide valid RDD YOLO weights (.pt)."
            self._load_failed_at = time.monotonic()
            logger.warning(self._load_error)
            return False

        try:
            from ultralytics import YOLO
            logger.info(f"Loading Road Damage YOLO model from: {weights_file} (device: {self.device})")
            self._model = YOLO(weights_file)
            self._load_error = None
            self._load_failed_at = None
            logger.info("Road damage model loaded successfully")
            return True
        except Exception as e:
            self._load_error = f"Failed to load YOLO weights ({weights_file}): {e}"
            self._load_failed_at = time.monotonic()
            logger.error(self._load_error)
            return False

    def is_available(self) -> bool:
        if self._model is None:
            self.load_model()
        return self._model is not None

    def infer(self, image_path: str, save_annotated: bool = True) -> InferenceResult:
        """Runs road distress inference on an input image file."""
        if not self.is_available():
            return InferenceResult(
                model_available=False,
                error=self._load_error or "Model weights unavailable.",
            )

        if not os.path.exists(image_path):
            return InferenceResult(model_available=True, error=f"File not found: {image_path}")

        try:
            img = cv2.imread(image_path)
            if img is None:
                return InferenceResult(
                    model_available=True,
                    error=f"Unsupported format or corrupt image file: {image_path}"
                )
            h, w = img.shape[:2]
            if h < 10 or w < 10:
                return InferenceResult(
                    model_available=True,
                    error=f"Image dimensions too small ({w}x{h}) for CV inference."
                )

            t0 = time.perf_counter()
            results = self._model(
                image_path,
                conf=self.conf_threshold,
                device=self.device,
                verbose=False,
            )
            
            # Check if primary pass produced detections
            has_boxes = any(r.boxes is not None and len(r.boxes) > 0 for r in results)
            is_sensitive_pass = False

            # If primary threshold found no detections, run an adaptive sensitive pass
            # down to 0.02. Crowdsourced mobile photos have varied perspective/lighting
            # where distress feature logits may be compressed below standard threshold.
            if not has_boxes and self.conf_threshold > SENSITIVE_PASS_CONF:
                candidate_results = self._model(
                    image_path,
                    conf=SENSITIVE_PASS_CONF,
                    device=self.device,
                    verbose=False,
                )
                if any(r.boxes is not None and len(r.boxes) > 0 for r in candidate_results):
                    results = candidate_results
                    is_sensitive_pass = True

            inference_ms = round((time.perf_counter() - t0) * 1000, 2)

            detections: List[Detection] = []
            dict_detections: List[Dict[str, Any]] = []

            for result in results:
                boxes = result.boxes
                if boxes is None:
                    continue
                for box in boxes:
                    cls_id = int(box.cls.item())
                    raw_conf = float(box.conf.item())
                    xyxy = box.xyxy[0].tolist()
                    code, category, dtype = RDD_CLASS_MAP.get(
                        cls_id, (f"D{cls_id:02d}", "unknown_defect", "other")
                    )
                    normalized_bbox = [
                        round(xyxy[0] / w, 4),
                        round(xyxy[1] / h, 4),
                        round(xyxy[2] / w, 4),
                        round(xyxy[3] / h, 4),
                    ]
                    
                    # For sensitive candidate detections, calibrate confidence
                    # into a provisional assessment range [0.35, 0.65]
                    if is_sensitive_pass:
                        calibrated_conf = calibrate_sensitive_confidence(raw_conf)
                    else:
                        calibrated_conf = round(raw_conf, 4)

                    det = Detection(
                        class_id=cls_id,
                        class_code=code,
                        damage_category=category,
                        damage_type=dtype,
                        confidence=calibrated_conf,
                        bbox_xyxy=normalized_bbox,
                        raw_confidence=round(raw_conf, 4),
                        sensitive_pass=is_sensitive_pass,
                    )
                    detections.append(det)
                    dict_detections.append({
                        "class_code": code,
                        "damage_type": dtype,
                        "confidence": calibrated_conf,
                        "bbox": normalized_bbox,
                    })

            # Severity estimation based on measurable 2D geometric features
            severity = estimate_damage_severity(dict_detections, image_width=w, image_height=h)
            if is_sensitive_pass and severity:
                severity.review_required = True
                severity.provisional = True
                severity.disclaimer = (
                    "Provisional detection identified via adaptive optical candidate pass. "
                    "Requires coordinator verification."
                )

            annotated = None
            if save_annotated and results:
                try:
                    annotated = results[0].plot()
                except Exception:
                    annotated = None

            return InferenceResult(
                detections=detections,
                inference_ms=inference_ms,
                model_available=True,
                annotated_image=annotated,
                image_width=w,
                image_height=h,
                severity_assessment=severity,
            )

        except Exception as exc:
            logger.exception(f"Inference execution failed on {image_path}: {exc}")
            return InferenceResult(model_available=True, error=str(exc))
