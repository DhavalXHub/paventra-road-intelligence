"""Live notifications between two signed-in people, and the repair team's work-order dashboard.

Two real browser windows: a coordinator and a repair crew. Nothing is reloaded; what the crew sees must arrive
over the live connection.
"""
from __future__ import annotations

import json
import re

import pytest

from helpers import BASE, COORD, SKIP_WITHOUT_STACK, TEAM, TEAM_NAME, expect, login, submit_report

pytestmark = SKIP_WITHOUT_STACK


def _token(page) -> str:
    return page.evaluate("localStorage.getItem('access_token')")


def _api(page, method: str, path: str, **kw):
    headers = {"Authorization": f"Bearer {_token(page)}", **kw.pop("headers", {})}
    return page.request.fetch(BASE + "/api/v1" + path, method=method, headers=headers, **kw)


def _report_id(coord, ref: str) -> str:
    items = _api(coord, "GET", f"/reports?search={ref}").json()
    items = items["items"] if isinstance(items, dict) else items
    return next(r["id"] for r in items if r["public_ref"] == ref)


def _team_id(coord) -> str:
    teams = _api(coord, "GET", "/teams").json()
    return next(t["id"] for t in teams if t["name"] == TEAM_NAME)


def _verify(coord, report_id: str) -> None:
    for status in ("under_review", "verified"):
        res = _api(coord, "PATCH", f"/reports/{report_id}/status",
                   data=json.dumps({"status": status}), headers={"Content-Type": "application/json"})
        assert res.ok, res.text()


def _assign(coord, report_id: str, team_id: str, notes: str) -> None:
    res = _api(coord, "POST", f"/reports/{report_id}/assign",
               data=json.dumps({"team_id": team_id, "notes": notes}), headers={"Content-Type": "application/json"})
    assert res.ok, res.text()


def test_assignment_reaches_the_open_crew_dashboard_live_and_goes_to_the_top(new_page):
    if not TEAM[1]:
        pytest.skip("team credentials not configured")
    citizen = new_page()
    ref = submit_report(citizen)

    crew = new_page()
    login(crew, *TEAM)
    expect(crew).to_have_url(re.compile(r"/team/jobs$"))
    expect(crew.get_by_text("Live updates on")).to_be_visible(timeout=20000)

    coord = new_page()
    login(coord, *COORD)
    # the coordinator's own bell tells them about the new report as it came in
    expect(coord.get_by_role("banner").get_by_role("button", name=re.compile("Notifications"))).to_be_visible()
    rid = _report_id(coord, ref)
    _verify(coord, rid)
    _assign(coord, rid, _team_id(coord), "Bring cold-mix patch material")

    # a pop-up appears on the crew's screen without any reload ...
    toast = crew.get_by_role("region", name="New notifications")
    expect(toast.get_by_text(f"New work order {ref}")).to_be_visible(timeout=15000)
    # ... the bell and the tab title count it ...
    expect(crew.get_by_role("banner").get_by_role("button", name=re.compile(r"Notifications, \d+\+? unread"))).to_be_visible()
    expect(crew).to_have_title(re.compile(r"^\(\d+\+?\) "))
    # ... and the new job is the first card in the list
    expect(crew.get_by_role("article").first).to_have_attribute("aria-label", f"Work order {ref}")
    expect(crew.get_by_role("article").first.get_by_text("Bring cold-mix patch material")).to_be_visible()
    expect(crew.get_by_role("article").first.get_by_text("New", exact=True)).to_be_visible()

    # clicking the pop-up marks it read
    toast.get_by_text(f"New work order {ref}").click()
    crew.get_by_role("banner").get_by_role("button", name=re.compile("Notifications")).click()
    panel = crew.get_by_role("dialog", name="Notifications")
    expect(panel.get_by_text(f"New work order {ref}")).to_be_visible()
    crew.keyboard.press("Escape")
    expect(panel).to_be_hidden()

    # the crew starts work; the coordinator is told live
    job = crew.get_by_role("article", name=f"Work order {ref}")
    job.get_by_role("button", name="Start On-Site Work").click()
    expect(coord.get_by_role("region", name="New notifications").get_by_text(f"Work started: {ref}")).to_be_visible(timeout=15000)
    assert crew.problems == [] and coord.problems == []


def test_dashboard_filters_sorts_and_searches_the_work_orders(new_page):
    if not TEAM[1]:
        pytest.skip("team credentials not configured")
    crew = new_page()
    login(crew, *TEAM)
    expect(crew.get_by_role("heading", name="Repair Work Orders")).to_be_visible()
    expect(crew.get_by_role("group", name="Filter work orders")).to_be_visible()
    cards = crew.get_by_role("article")

    # the Open tab follows the server order: newest assignment first
    jobs = _api(crew, "GET", "/teams/my-jobs").json()
    open_refs = [j["public_ref"] for j in jobs if j["status"] in ("assigned", "in_progress")]
    if open_refs:
        expect(cards.first).to_be_visible()
        shown = [c.get_attribute("aria-label").replace("Work order ", "") for c in cards.all()]
        assert shown == open_refs[: len(shown)], "the Open tab must follow the API order (newest assignment first)"
    stamps = [j["assigned_at"] for j in jobs]
    assert stamps == sorted(stamps, reverse=True), "the API must return the newest assignment first"

    # search narrows the list, an unmatched search says so
    crew.get_by_label("Search work orders").fill("zzzz-no-such-place")
    expect(crew.get_by_text("No work orders match your search")).to_be_visible()
    crew.get_by_label("Search work orders").fill("")

    crew.get_by_role("button", name=re.compile(r"^Completed")).click()
    expect(crew.get_by_role("button", name=re.compile(r"^Completed"))).to_have_attribute("aria-pressed", "true")
    crew.get_by_label("Sort by").select_option(label="Highest priority")
    assert crew.problems == []
