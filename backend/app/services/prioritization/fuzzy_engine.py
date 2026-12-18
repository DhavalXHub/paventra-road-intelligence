"""
Fuzzy Priority Inference Engine for Road Damage Reports.

Mamdani-type fuzzy inference system (FIS):
  - triangular membership functions (shoulders where two parameters coincide)
  - min for AND / implication, max for aggregation (scikit-fuzzy defaults)
  - centroid defuzzification (scikit-fuzzy default for the output variable)

Single source of truth
  ``UNIVERSES``, ``MEMBERSHIPS`` and ``RULES`` below define the whole model. The control system, the
  reported membership degrees, the rule-level explanation and the public ``/analytics/fuzzy-metadata``
  endpoint are all derived from them, so documentation can no longer drift from the engine.

Inputs (universes of discourse)
  - severity:              [0, 10]   estimated damage severity
  - traffic:               [0, 10]   traffic volume / road class
  - time_days:             [0, 365]  days since the report was submitted
  - safety:                [0, 10]   immediate pedestrian / two-wheeler hazard
Output
  - priority:              [0, 100]  repair priority

Tiers: LOW < 25 <= MEDIUM < 50 <= MEDIUM_HIGH < 70 <= HIGH < 85 <= CRITICAL
"""

import logging
import operator
from dataclasses import dataclass
from functools import reduce
from typing import Optional, List, Dict, Any, Tuple

import numpy as np

logger = logging.getLogger(__name__)

try:
    import skfuzzy as fuzz
    from skfuzzy import control as ctrl
    SKFUZZY_AVAILABLE = True
except ImportError:
    SKFUZZY_AVAILABLE = False
    logger.warning("scikit-fuzzy not available, using baseline weighted scoring")


# ── model definition ──────────────────────────────────────────────────────────

# name -> (start, stop-for-np.arange, step, unit, reported_min, reported_max)
UNIVERSES: Dict[str, Tuple[float, float, float, str, float, float]] = {
    "severity": (0.0, 10.1, 0.1, "distress_score", 0.0, 10.0),
    "traffic": (0.0, 10.1, 0.1, "volume_index", 0.0, 10.0),
    "time_days": (0.0, 365.1, 1.0, "days", 0.0, 365.0),
    "safety": (0.0, 10.1, 0.1, "hazard_index", 0.0, 10.0),
    "priority": (0.0, 100.1, 0.5, "priority_score", 0.0, 100.0),
}

# variable -> term -> (a, b, c) of a triangular membership function
MEMBERSHIPS: Dict[str, Dict[str, Tuple[float, float, float]]] = {
    "severity": {
        "low": (0.0, 0.0, 4.0), "moderate": (2.0, 5.0, 8.0),
        "high": (6.0, 8.0, 10.0), "critical": (8.5, 10.0, 10.0),
    },
    "traffic": {"low": (0.0, 0.0, 4.0), "medium": (2.0, 5.0, 8.0), "high": (6.0, 10.0, 10.0)},
    "time_days": {
        "short": (0.0, 0.0, 30.0), "medium": (14.0, 60.0, 120.0),
        "long": (60.0, 120.0, 200.0), "very_long": (150.0, 365.0, 365.0),
    },
    "safety": {"low": (0.0, 0.0, 4.0), "medium": (2.0, 5.0, 8.0), "high": (6.0, 10.0, 10.0)},
    "priority": {
        "low": (0.0, 0.0, 30.0), "medium": (20.0, 37.0, 55.0), "medium_high": (45.0, 60.0, 75.0),
        "high": (65.0, 78.0, 90.0), "critical": (85.0, 100.0, 100.0),
    },
}


@dataclass(frozen=True)
class RuleSpec:
    id: str
    antecedents: Tuple[Tuple[str, str], ...]     # (variable, term) pairs joined with AND
    consequent: str                              # term of the output variable "priority"

    @property
    def text(self) -> str:
        condition = " AND ".join(f"{var} IS {term}" for var, term in self.antecedents)
        return f"{self.id}: IF {condition} THEN priority IS {self.consequent}"


def _r(rule_id: str, consequent: str, *antecedents: Tuple[str, str]) -> RuleSpec:
    return RuleSpec(rule_id, tuple(antecedents), consequent)


RULES: Tuple[RuleSpec, ...] = (
    # Critical hazards
    _r("R01", "critical", ("severity", "critical"), ("safety", "high")),
    _r("R02", "critical", ("severity", "critical"), ("safety", "medium")),
    _r("R03", "high", ("severity", "critical"), ("safety", "low")),
    _r("R04", "critical", ("severity", "high"), ("safety", "high")),
    # High-priority conditions
    _r("R05", "high", ("severity", "high"), ("traffic", "high")),
    _r("R06", "high", ("severity", "high"), ("traffic", "medium")),
    _r("R07", "medium_high", ("severity", "high"), ("traffic", "low")),
    _r("R08", "high", ("severity", "moderate"), ("safety", "high")),
    _r("R09", "high", ("severity", "moderate"), ("time_days", "very_long")),
    _r("R10", "high", ("severity", "moderate"), ("time_days", "long"), ("traffic", "high")),
    # Medium-high conditions
    _r("R11", "medium_high", ("traffic", "high"), ("severity", "moderate")),
    _r("R12", "medium_high", ("severity", "moderate"), ("safety", "medium")),
    _r("R13", "medium_high", ("severity", "low"), ("safety", "high")),
    # Medium conditions
    _r("R14", "medium", ("severity", "moderate"), ("traffic", "medium")),
    _r("R15", "medium", ("severity", "moderate"), ("traffic", "low")),
    _r("R16", "medium", ("severity", "low"), ("time_days", "very_long")),
    _r("R17", "medium", ("severity", "low"), ("traffic", "high"), ("time_days", "long")),
    # Low conditions
    _r("R18", "low", ("severity", "low"), ("safety", "low")),
    _r("R19", "low", ("severity", "low"), ("time_days", "short")),
    _r("R20", "low", ("severity", "low"), ("traffic", "medium")),
    _r("R21", "low", ("severity", "low"), ("traffic", "low")),
    # Escalation fallbacks
    _r("R22", "high", ("safety", "high"), ("traffic", "high")),
    _r("R23", "high", ("time_days", "very_long"), ("traffic", "high")),
)

# The 23 rules above do not cover every input combination. An exhaustive scan of the input space
# (see tests/test_fuzzy_coverage.py) finds exactly one region where no rule fires: low severity AND
# high traffic AND mid-age (30-60 days) AND mid safety (about 0.1 % of the space). Previously
# scikit-fuzzy could not defuzzify there and the engine silently returned the *linear baseline*.
# Adding or widening a rule to cover it would also change results in the surrounding region where
# rules already fire (measured: 56 existing results moved by up to 17 points), so instead the
# model has a standard default ("else") rule that applies only when NO other rule fires. Existing
# results are therefore bit-for-bit unchanged. "medium" was chosen because it matches the tier the
# old baseline fallback produced in this region (MEDIUM).
DEFAULT_RULE = RuleSpec("DEFAULT", (), "medium")
DEFAULT_RULE_TEXT = "DEFAULT: IF no other rule fires THEN priority IS medium"

INPUT_VARIABLES = ("severity", "traffic", "time_days", "safety")


def describe_model() -> Dict[str, Any]:
    """Serializable description of the model (used by the public metadata endpoint)."""
    return {
        "universes_of_discourse": {
            name: {"min": lo, "max": hi, "unit": unit, "step": step}
            for name, (_, _, step, unit, lo, hi) in UNIVERSES.items()
        },
        "membership_functions": {
            var: {term: {"type": "trimf", "params": [float(p) for p in params]} for term, params in terms.items()}
            for var, terms in MEMBERSHIPS.items()
        },
        "rules_count": len(RULES),
        "rule_base": [rule.text for rule in RULES],
        "default_rule": DEFAULT_RULE_TEXT,
    }


# ── data classes ──────────────────────────────────────────────────────────────

@dataclass
class FuzzyInputs:
    """Validated inputs for the fuzzy priority engine with safe default midpoints."""
    severity: Optional[float] = 5.0
    traffic_exposure: Optional[float] = 5.0
    time_unresolved_days: Optional[float] = 0.0
    safety_urgency: Optional[float] = 5.0

    def __post_init__(self) -> None:
        s = 5.0 if self.severity is None else self.severity
        t = 5.0 if self.traffic_exposure is None else self.traffic_exposure
        d = 0.0 if self.time_unresolved_days is None else self.time_unresolved_days
        u = 5.0 if self.safety_urgency is None else self.safety_urgency
        self.severity = float(np.clip(s, 0.0, 10.0))
        self.traffic_exposure = float(np.clip(t, 0.0, 10.0))
        self.time_unresolved_days = float(np.clip(d, 0.0, 365.0))
        self.safety_urgency = float(np.clip(u, 0.0, 10.0))

    def as_variables(self) -> Dict[str, float]:
        return {
            "severity": self.severity,
            "traffic": self.traffic_exposure,
            "time_days": self.time_unresolved_days,
            "safety": self.safety_urgency,
        }


@dataclass
class FuzzyResult:
    """Result of the fuzzy inference computation with explainability."""
    priority_score: float
    priority_label: str
    top_contributing_factors: List[Dict[str, Any]]
    baseline_score: float
    engine_used: str
    inputs: Dict[str, float]
    membership_activations: Optional[Dict[str, Dict[str, float]]] = None
    fired_rules: Optional[List[Dict[str, Any]]] = None
    explanation_narrative: Optional[str] = None


# ── scoring helpers ───────────────────────────────────────────────────────────

def _severity_from_label(label: str) -> float:
    """Convert a severity label string to a numeric input."""
    mapping = {"low": 2.0, "moderate": 5.0, "high": 8.0, "critical": 9.5}
    return mapping.get(label.lower(), 5.0)


def _priority_label(score: float) -> str:
    if score >= 85:
        return "CRITICAL"
    elif score >= 70:
        return "HIGH"
    elif score >= 50:
        return "MEDIUM_HIGH"
    elif score >= 25:
        return "MEDIUM"
    else:
        return "LOW"


def _baseline_score(inputs: FuzzyInputs) -> float:
    """Simple weighted linear formula for comparative academic benchmarking."""
    w_severity = 0.35
    w_traffic = 0.20
    w_time = 0.20
    w_safety = 0.25
    normalized_time = min(inputs.time_unresolved_days / 180.0, 1.0) * 10.0
    raw = (
        w_severity * inputs.severity
        + w_traffic * inputs.traffic_exposure
        + w_time * normalized_time
        + w_safety * inputs.safety_urgency
    )
    return float(np.clip(raw * 10.0, 0.0, 100.0))


def _calculate_tri_membership(x: float, a: float, b: float, c: float) -> float:
    """Evaluates triangular membership function at point x, supporting shoulder extensions."""
    if a == b and x <= a:
        return 1.0
    if b == c and x >= c:
        return 1.0
    if x <= a or x >= c:
        return 0.0
    if a < x <= b:
        return (x - a) / (b - a) if b != a else 1.0
    if b < x < c:
        return (c - x) / (c - b) if c != b else 1.0
    return 0.0


def _raw_memberships(variables: Dict[str, float]) -> Dict[str, Dict[str, float]]:
    return {
        var: {term: _calculate_tri_membership(variables[var], *params) for term, params in MEMBERSHIPS[var].items()}
        for var in INPUT_VARIABLES
    }


def evaluate_all_memberships(inputs: FuzzyInputs) -> Dict[str, Dict[str, float]]:
    """Membership degree of every linguistic term, rounded to 3 decimals."""
    raw = _raw_memberships(inputs.as_variables())
    return {var: {term: round(mu, 3) for term, mu in terms.items()} for var, terms in raw.items()}


def rule_firing_strengths(inputs: FuzzyInputs) -> List[Dict[str, Any]]:
    """Rules with non-zero firing strength (min of their antecedent degrees), strongest first.

    This is the genuine rule-level explanation of a result: which rules fired and how strongly.
    """
    mu = _raw_memberships(inputs.as_variables())
    fired = []
    for rule in RULES:
        strength = min(mu[var][term] for var, term in rule.antecedents)
        if strength > 0.0:
            fired.append({
                "rule": rule.id,
                "text": rule.text,
                "strength": round(strength, 4),
                "consequent": rule.consequent,
            })
    fired.sort(key=lambda item: item["strength"], reverse=True)
    return fired


def _contributing_factors(inputs: FuzzyInputs, score: float) -> List[Dict[str, Any]]:
    """Coarse, human-readable drivers chosen by simple input thresholds.

    NOTE: these are threshold callouts on the inputs, not a decomposition of the inference;
    see ``rule_firing_strengths`` / ``FuzzyResult.fired_rules`` for the rules that actually fired.
    """
    factors = []
    if inputs.severity >= 8.5:
        factors.append({"factor": "Critical damage extent", "weight": "strong", "value": inputs.severity})
    elif inputs.severity >= 6.5:
        factors.append({"factor": "High damage severity", "weight": "strong", "value": inputs.severity})
    elif inputs.severity >= 4.5:
        factors.append({"factor": "Moderate damage severity", "weight": "medium", "value": inputs.severity})

    if inputs.safety_urgency >= 7.5:
        factors.append({"factor": "High safety / pedestrian hazard", "weight": "strong", "value": inputs.safety_urgency})

    if inputs.traffic_exposure >= 7.0:
        factors.append({"factor": "Heavy traffic exposure", "weight": "medium", "value": inputs.traffic_exposure})

    if inputs.time_unresolved_days >= 90:
        factors.append({"factor": f"Unresolved for {int(inputs.time_unresolved_days)} days", "weight": "medium", "value": inputs.time_unresolved_days})
    elif inputs.time_unresolved_days >= 30:
        factors.append({"factor": f"Pending for {int(inputs.time_unresolved_days)} days", "weight": "low", "value": inputs.time_unresolved_days})

    return factors[:4]


def _generate_narrative(inputs: FuzzyInputs, fuzzy_score: float, baseline_score: float) -> str:
    """Short explanation comparing the fuzzy score with the linear baseline."""
    delta = fuzzy_score - baseline_score
    label = _priority_label(fuzzy_score)

    narrative = f"The Mamdani Fuzzy Inference System assigned a priority score of {fuzzy_score:.1f}/100 ({label}). "

    if delta > 10.0:
        narrative += (
            f"The fuzzy score is significantly higher than the linear baseline ({baseline_score:.1f}/100, +{delta:.1f} pts) "
            "because the non-linear fuzzy rule base escalated priority due to compounding risk factors "
            "(e.g., severe localized hazard or prolonged unaddressed exposure) that linear weighted sums dilute."
        )
    elif delta < -10.0:
        narrative += (
            f"The fuzzy score is lower than the linear baseline ({baseline_score:.1f}/100, {delta:.1f} pts) "
            "because the fuzzy inference system safely subdued priority for low-severity distress despite moderate traffic, "
            "preventing premature crew dispatch for minor non-structural cosmetic wear."
        )
    else:
        narrative += (
            f"The fuzzy assessment closely correlates with the linear baseline ({baseline_score:.1f}/100) "
            "reflecting balanced, moderate road distress under standard municipal operating conditions."
        )

    return narrative


# ── engine ────────────────────────────────────────────────────────────────────

class FuzzyPriorityEngine:
    """Singleton Mamdani fuzzy priority inference engine."""

    _instance: Optional["FuzzyPriorityEngine"] = None
    _control_system: Any = None
    _default_rule_score: Optional[float] = None
    _initialized: bool = False

    def __new__(cls) -> "FuzzyPriorityEngine":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def _build_system(self) -> None:
        """Construct the Mamdani control system from ``UNIVERSES``, ``MEMBERSHIPS`` and ``RULES``."""
        universes = {
            name: np.arange(start, stop, step) for name, (start, stop, step, *_rest) in UNIVERSES.items()
        }
        variables: Dict[str, Any] = {}
        for name in INPUT_VARIABLES:
            variables[name] = ctrl.Antecedent(universes[name], name)
        variables["priority"] = ctrl.Consequent(universes["priority"], "priority")
        for var, terms in MEMBERSHIPS.items():
            for term, params in terms.items():
                variables[var][term] = fuzz.trimf(universes[var], list(params))

        rules = [
            ctrl.Rule(
                reduce(operator.and_, (variables[var][term] for var, term in spec.antecedents)),
                variables["priority"][spec.consequent],
            )
            for spec in RULES
        ]
        self._control_system = ctrl.ControlSystem(rules)
        # Output of the default rule: the centroid of its consequent set, i.e. exactly what
        # scikit-fuzzy would return if a rule with this consequent were the only one firing.
        default_mf = fuzz.trimf(universes["priority"], list(MEMBERSHIPS["priority"][DEFAULT_RULE.consequent]))
        self._default_rule_score = float(fuzz.defuzz(universes["priority"], default_mf, "centroid"))
        logger.info("Built Mamdani fuzzy priority control system with %d rules.", len(rules))

    def initialize(self) -> None:
        if self._initialized:
            return
        if SKFUZZY_AVAILABLE:
            try:
                self._build_system()
                self._initialized = True
            except Exception as e:
                logger.error(f"Failed to build fuzzy system: {e}")
                self._initialized = True
        else:
            self._initialized = True

    def compute(self, inputs: FuzzyInputs) -> FuzzyResult:
        """Computes the defuzzified priority score using Mamdani inference."""
        if not self._initialized:
            self.initialize()

        baseline = _baseline_score(inputs)
        raw_inputs = {
            "severity": inputs.severity,
            "traffic_exposure": inputs.traffic_exposure,
            "time_unresolved_days": inputs.time_unresolved_days,
            "safety_urgency": inputs.safety_urgency,
        }

        memberships = evaluate_all_memberships(inputs)
        fired = rule_firing_strengths(inputs)
        score = baseline
        engine = "baseline"

        if SKFUZZY_AVAILABLE and self._control_system is not None and not fired:
            # No rule fires for this input combination (the known coverage gap): apply the explicit
            # default rule instead of silently substituting the linear baseline.
            score = self._default_rule_score
            engine = "fuzzy_mamdani_default_rule"
            fired = [{"rule": DEFAULT_RULE.id, "text": DEFAULT_RULE_TEXT, "strength": 1.0,
                      "consequent": DEFAULT_RULE.consequent}]
        elif SKFUZZY_AVAILABLE and self._control_system is not None:
            try:
                # Instantiate fresh simulation per invocation for thread safety
                sim = ctrl.ControlSystemSimulation(self._control_system)
                sim.input["severity"] = inputs.severity
                sim.input["traffic"] = inputs.traffic_exposure
                sim.input["time_days"] = inputs.time_unresolved_days
                sim.input["safety"] = inputs.safety_urgency
                sim.compute()
                score = float(np.clip(sim.output["priority"], 0.0, 100.0))
                engine = "fuzzy_mamdani"
            except Exception as e:
                logger.warning("Fuzzy inference failed (%s) for inputs %s; using baseline fallback", e, raw_inputs)
                score = baseline
                engine = "baseline_fallback"

        narrative = _generate_narrative(inputs, score, baseline)

        return FuzzyResult(
            priority_score=round(score, 2),
            priority_label=_priority_label(score),
            top_contributing_factors=_contributing_factors(inputs, score),
            baseline_score=round(baseline, 2),
            engine_used=engine,
            inputs=raw_inputs,
            membership_activations=memberships,
            fired_rules=fired,
            explanation_narrative=narrative,
        )


_engine = FuzzyPriorityEngine()


def compute_priority(
    severity_label: Optional[str] = "moderate",
    traffic_exposure: Optional[float] = 5.0,
    time_unresolved_days: Optional[float] = 0.0,
    safety_urgency: Optional[float] = 5.0,
    severity_numeric: Optional[float] = None,
) -> FuzzyResult:
    """Public API for computing repair priority."""
    _engine.initialize()

    if severity_numeric is not None:
        sev_numeric = severity_numeric
    elif severity_label:
        sev_numeric = _severity_from_label(severity_label)
    else:
        sev_numeric = 5.0

    inputs = FuzzyInputs(
        severity=sev_numeric,
        traffic_exposure=traffic_exposure,
        time_unresolved_days=time_unresolved_days,
        safety_urgency=safety_urgency,
    )
    return _engine.compute(inputs)
