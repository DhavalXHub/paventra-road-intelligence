"""Fuzzy engine: rule coverage, explanation fidelity, documented examples and known model limits."""
import itertools
import json
import random
from pathlib import Path

import numpy as np
import pytest
from skfuzzy import control as ctrl

import app.services.prioritization.fuzzy_engine as fe
from app.services.prioritization.fuzzy_engine import (
    DEFAULT_RULE_TEXT, MEMBERSHIPS, RULES, FuzzyInputs, _calculate_tri_membership, compute_priority,
    rule_firing_strengths,
)

GOLDEN_ROWS = json.loads((Path(__file__).parent / "fixtures" / "fuzzy_golden.json").read_text(encoding="utf-8"))["rows"]


def _run(s=5.0, t=5.0, d=0.0, u=5.0):
    return compute_priority(severity_numeric=s, traffic_exposure=t, time_unresolved_days=d, safety_urgency=u)


# ── coverage: exhaustive analytic scan ────────────────────────────────────────

def _uncovered_points(step=0.5, day_step=10.0):
    axes = {
        "severity": np.arange(0, 10 + 1e-9, step), "traffic": np.arange(0, 10 + 1e-9, step),
        "time_days": np.arange(0, 365 + 1e-9, day_step), "safety": np.arange(0, 10 + 1e-9, step),
    }
    order = ["severity", "traffic", "time_days", "safety"]
    shape = [len(axes[v]) for v in order]
    mu = {}
    for pos, var in enumerate(order):
        for term, params in MEMBERSHIPS[var].items():
            view = [1] * 4
            view[pos] = -1
            mu[(var, term)] = np.array([_calculate_tri_membership(x, *params) for x in axes[var]]).reshape(view)
    strength = np.zeros(shape)
    for rule in RULES:
        s = None
        for var, term in rule.antecedents:
            s = mu[(var, term)] if s is None else np.minimum(s, mu[(var, term)])
        strength = np.maximum(strength, np.broadcast_to(s, shape))
    idx = np.argwhere(strength <= 0.0)
    return [tuple(float(axes[v][i[k]]) for k, v in enumerate(order)) for i in idx], int(strength.size)


def test_the_only_region_without_a_firing_rule_is_the_one_documented_hole():
    points, total = _uncovered_points()
    assert total > 300_000
    for s, t, d, u in points:                         # everything not covered by a rule lies in this box
        assert s <= 2.0 and t >= 8.0 and 30.0 <= d <= 60.0 and 4.0 <= u <= 6.0, (s, t, d, u)
    assert len(points) / total < 0.005                # and it is tiny (about 0.1 % of the input space)


def test_uncovered_inputs_get_the_default_rule_and_covered_inputs_never_do():
    points, _ = _uncovered_points()
    assert points, "if the rule base now covers everything, remove DEFAULT_RULE and this test"
    for p in points[:: max(1, len(points) // 40)]:
        r = _run(*p)
        assert r.engine_used == "fuzzy_mamdani_default_rule" and r.priority_score == 37.33
    rng = random.Random(11)
    hole = set(points)
    for _ in range(150):
        p = (rng.choice(range(21)) * 0.5, rng.choice(range(21)) * 0.5, rng.choice(range(0, 366, 10)), rng.choice(range(21)) * 0.5)
        if p not in hole:
            assert _run(*p).engine_used == "fuzzy_mamdani"


def test_the_linear_baseline_is_never_silently_substituted():
    rng = random.Random(3)
    for _ in range(600):
        r = _run(rng.uniform(-3, 13), rng.uniform(-3, 13), rng.uniform(-20, 400), rng.uniform(-3, 13))   # incl. out-of-range
        assert r.engine_used in ("fuzzy_mamdani", "fuzzy_mamdani_default_rule")
        assert 0.0 <= r.priority_score <= 100.0 and r.priority_label == fe._priority_label(r.priority_score)
    assert all(row[7] != "baseline_fallback" or _run(*row[:4]).engine_used != "baseline_fallback" for row in GOLDEN_ROWS)


def test_default_rule_is_the_centroid_of_the_medium_set_and_explains_itself():
    r = _run(0.0, 10.0, 45.0, 5.0)
    assert r.priority_score == 37.33 and r.priority_label == "MEDIUM"
    assert r.fired_rules == [{"rule": "DEFAULT", "text": DEFAULT_RULE_TEXT, "strength": 1.0, "consequent": "medium"}]
    assert fe.describe_model()["default_rule"] == DEFAULT_RULE_TEXT


# ── explanation fidelity: our rule strengths are scikit-fuzzy's ───────────────

def test_reported_rule_strengths_equal_scikit_fuzzy_activation():
    fe._engine.initialize()
    system = fe._engine._control_system
    checked = 0
    for s, t, d, u, *_ in GOLDEN_ROWS[::25]:
        sim = ctrl.ControlSystemSimulation(system)
        sim.input["severity"], sim.input["traffic"], sim.input["time_days"], sim.input["safety"] = s, t, d, u
        mine = {f["rule"]: f["strength"] for f in rule_firing_strengths(FuzzyInputs(s, t, d, u))}
        if not mine:
            continue                                   # default-rule point: scikit-fuzzy cannot defuzzify it
        sim.compute()
        for spec, rule in zip(RULES, system.rules):
            assert mine.get(spec.id, 0.0) == pytest.approx(float(rule.aggregate_firing[sim]), abs=1e-4), (spec.id, s, t, d, u)
        checked += 1
    assert checked > 40


# ── documented examples, verified ─────────────────────────────────────────────

def test_worked_example_from_the_audit_is_reproduced():
    r = _run(9.0, 1.5, 1.0, 10.0)
    assert (r.priority_score, r.baseline_score, r.priority_label) == (71.39, 59.61, "HIGH")
    assert {f["rule"]: f["strength"] for f in r.fired_rules} == {"R04": 0.5, "R07": 0.5, "R01": 0.3333}


def test_high_safety_does_not_guarantee_a_high_priority():
    """Corrects an old claim ('safety >= 8 always gives >= 78'): minor damage in a hazardous spot stays moderate."""
    r = _run(1.0, 1.0, 0.0, 9.0)
    assert (r.priority_score, r.baseline_score, r.priority_label) == (35.25, 28.0, "MEDIUM")
    below = [p for p in itertools.product([1, 3, 5, 7, 9], [1, 5, 9], [0, 60], [8, 10]) if _run(*p).priority_score < 78]
    assert len(below) > 0


def test_critical_severity_with_high_safety_is_critical():
    assert _run(10.0, 0.0, 0.0, 10.0).priority_label == "CRITICAL"


# ── known model limitation: priority is not monotone in its inputs ────────────
# Measured on a seeded sample: raising an input can LOWER the score (time up to ~14 points, traffic ~6,
# safety ~6, severity ~3). Centroid defuzzification over rules with different consequents causes this.
# These strict-xfail tests keep the limitation visible; if the rule base is redesigned and they start
# passing, strict mode fails the suite so the markers get removed.

def _drops(vary, axis, contexts=25, seed=5):
    rng = random.Random(seed)
    worst = 0.0
    for _ in range(contexts):
        base = dict(s=rng.choice([0, 2.5, 5, 7.5, 10]), t=rng.choice([0, 2.5, 5, 7.5, 10]),
                    d=rng.choice([0, 15, 45, 90, 180, 365]), u=rng.choice([0, 2.5, 5, 7.5, 10]))
        scores = [_run(**{**base, vary: v}).priority_score for v in axis]
        worst = max(worst, max(a - b for a, b in zip(scores, scores[1:])))
    return worst


@pytest.mark.xfail(strict=True, reason="priority can decrease as days-unresolved increases (measured up to ~14 points)")
def test_priority_is_non_decreasing_in_days_unresolved():
    assert _drops("d", [0, 15, 30, 60, 90, 120, 180, 240, 300, 365]) <= 0.005


@pytest.mark.xfail(strict=True, reason="priority can decrease as severity increases (measured up to ~3 points)")
def test_priority_is_non_decreasing_in_severity():
    assert _drops("s", [i * 0.5 for i in range(21)]) <= 0.005
