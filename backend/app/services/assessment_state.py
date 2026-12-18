"""Plain-language states for a report, derived from data that is already stored (no extra columns).

Three things are tracked separately and must never be mixed up:

  * AI assessment : did the YOLO model actually run on this report?          -> ai_assessment_state
  * Severity      : who decided the severity, the model or a coordinator?    -> severity_source
  * Repair        : where is the repair, and has a coordinator verified it?  -> repair_label

A coordinator can verify severity by hand and resolve a report even when the AI never ran (public demo, no photo,
model off). A manual severity is never labelled as an AI prediction.
"""
from __future__ import annotations

# assessment_status values that mean the model really analysed the photo
_AI_RAN = {"COMPLETED", "REVIEW_REQUIRED", "NO_DETECTIONS"}
# values that mean the model did not (or could not) produce an assessment
_AI_NOT_AVAILABLE = {"MANUAL_TRIAGE", "NO_IMAGE", "FAILED", "OVERRIDDEN", "AUTOMATED_TEST_ARTIFACT"}

_REPAIR_LABELS = {
    "submitted": "Submitted",
    "under_review": "Under review",
    "verified": "Verified, awaiting assignment",
    "assigned": "Repair assigned",
    "in_progress": "Repair in progress",
    "pending_verification": "Awaiting repair verification",
    "resolved": "Resolved (repair verified)",
    "rejected": "Rejected",
}


def ai_assessment_state(ai_assessed_at, assessment_status: str | None, model_enabled: bool = True,
                        has_ai_result: bool = False) -> str:
    """'ai_assessed' only if the model really analysed the photo. The status says so (a timestamp alone is not
    proof, older rows were stamped before the model was checked), except after a human correction: the status then
    reads OVERRIDDEN, and the stored model output (confidence, timing or detections) is the evidence that the AI ran.
    'not_available' if it cannot run (model off, no photo, failed, or only a human set the values); else 'pending'."""
    status = (assessment_status or "").upper()
    if ai_assessed_at is not None and (status in _AI_RAN or (status == "OVERRIDDEN" and has_ai_result)):
        return "ai_assessed"
    if status in _AI_NOT_AVAILABLE or not model_enabled:
        return "not_available"
    return "pending"


def severity_source(severity, severity_is_estimated: bool) -> str:
    """'manual' = verified by a coordinator, 'ai_estimate' = estimated by the model, 'none' = not set yet."""
    if severity is None:
        return "none"
    return "ai_estimate" if severity_is_estimated else "manual"


def assessment_label(ai_state: str, source: str) -> str:
    if source == "manual":
        return "Manually assessed"
    if ai_state == "ai_assessed" and source == "ai_estimate":
        return "AI assessed"
    return "Awaiting assessment"


def repair_label(status: str) -> str:
    return _REPAIR_LABELS.get(status, status.replace("_", " ").capitalize())
