"""The refactored fuzzy engine reproduces the pre-refactor engine (golden regression).

The fixture ``fixtures/fuzzy_golden.json`` was captured from the engine *before* it was refactored and
is NOT edited. Four of its 1,750 rows record a defect rather than intended behaviour: for those inputs
no rule fires and the old engine silently answered with the linear baseline (``engine == "baseline_fallback"``).
Closing that gap is the one intended behavioural change, so:

* every other row must still match exactly (unchanged strictness), and
* the defect rows - identified from the fixture itself, never hard-coded - must now be answered by the
  explicit default rule, stay in the same priority tier, and no longer be reported as a baseline fallback.
"""
import json
from pathlib import Path

from app.services.prioritization.fuzzy_engine import RULES, compute_priority, describe_model

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "fuzzy_golden.json").read_text(encoding="utf-8"))
DEFECT_ENGINE = "baseline_fallback"
DEFECT_ROWS = [row for row in GOLDEN["rows"] if row[7] == DEFECT_ENGINE]
REGRESSION_ROWS = [row for row in GOLDEN["rows"] if row[7] != DEFECT_ENGINE]


def _run(s, t, d, u):
    return compute_priority(severity_numeric=s, traffic_exposure=t, time_unresolved_days=d, safety_urgency=u)


def test_every_golden_row_is_reproduced_exactly():
    mismatches = []
    for s, t, d, u, score, baseline, label, engine in REGRESSION_ROWS:
        r = _run(s, t, d, u)
        if (r.priority_score, r.baseline_score, r.priority_label, r.engine_used) != (score, baseline, label, engine):
            mismatches.append(((s, t, d, u), (score, label, engine), (r.priority_score, r.priority_label, r.engine_used)))
    assert not mismatches, mismatches[:5]


def test_the_exception_set_is_exactly_the_documented_defect_and_cannot_grow_silently():
    assert len(GOLDEN["rows"]) == 1750
    assert len(DEFECT_ROWS) == 4 and len(REGRESSION_ROWS) == 1746
    # all four are the same physical situation: low severity, high traffic, mid-age, mid safety
    assert all(s <= 1.0 and t == 10.0 and 30.0 <= d <= 60.0 and u == 5.0 for s, t, d, u, *_ in DEFECT_ROWS)


def test_defect_rows_now_use_the_explicit_default_rule_instead_of_the_silent_baseline():
    for s, t, d, u, old_score, baseline, old_label, _ in DEFECT_ROWS:
        r = _run(s, t, d, u)
        assert r.engine_used == "fuzzy_mamdani_default_rule" != DEFECT_ENGINE
        assert r.priority_label == old_label                       # same tier as before (MEDIUM)
        assert r.baseline_score == baseline                        # the comparison baseline is unchanged
        assert [f["rule"] for f in r.fired_rules] == ["DEFAULT"]   # and the explanation says so
        assert r.priority_score == 37.33                           # centroid of the 'medium' output set


def test_public_metadata_is_identical_to_what_it_was_when_hand_written():
    before = GOLDEN["metadata_before"]
    now = describe_model()
    assert now["membership_functions"] == before["membership_functions"]
    assert now["rule_base"] == before["rule_base"]
    assert now["rules_count"] == before["rules_count"] == len(RULES) == 23
    assert now["universes_of_discourse"] == before["universes_of_discourse"]
