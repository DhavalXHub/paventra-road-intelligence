"""Hotspot analysis in the browser (coordinator map).

  * Feature OFF (default stack): the map looks and behaves as before and the API reports enabled=false.
  * Feature ON (E2E_HOTSPOTS_ENABLED=1; backend started with HOTSPOT_ANALYSIS_ENABLED=true): three real reports
    submitted from the same spot form one hotspot, shown on the map and in an accessible ranked table.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from helpers import BASE, COORD, SKIP_WITHOUT_STACK, TEAM, login, submit_report

playwright_sync = pytest.importorskip("playwright.sync_api")
expect = playwright_sync.expect
pytestmark = SKIP_WITHOUT_STACK

ON = os.environ.get("E2E_HOTSPOTS_ENABLED") == "1"
only_on = pytest.mark.skipif(not ON, reason="needs a stack started with HOTSPOT_ANALYSIS_ENABLED=true")
only_off = pytest.mark.skipif(ON, reason="checks the default (feature off) stack")


def _api(page, path: str):
    token = page.evaluate("localStorage.getItem('access_token')")
    return page.request.get(BASE + "/api/v1" + path, headers={"Authorization": f"Bearer {token}"})


def _scan_axe(page):
    axe_js = os.environ.get("E2E_AXE_JS")
    if axe_js:
        page.add_script_tag(content=Path(axe_js).read_text(encoding="utf-8"))
        res = page.evaluate("axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
        assert not res["violations"], "axe: " + "; ".join(f"{v['id']} {v['nodes'][0]['target']}" for v in res["violations"])


@only_off
def test_with_the_feature_off_the_map_is_unchanged(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/map")
    expect(page.get_by_role("heading", name="Map view")).to_be_visible()
    expect(page.get_by_text("Show hotspots")).to_have_count(0)
    expect(page.get_by_role("heading", name="Damage hotspots")).to_have_count(0)
    assert _api(page, "/analytics/hotspots").json() == {"enabled": False, "hotspots": []}


@only_on
def test_reports_from_the_same_spot_form_a_hotspot_on_the_map(new_page):
    page = new_page()
    for _ in range(3):
        submit_report(page)
    login(page, *COORD)
    page.goto(BASE + "/coordinator/map")
    expect(page.get_by_role("heading", name="Damage hotspots")).to_be_visible(timeout=30000)
    expect(page.get_by_text("does not change any report's priority")).to_be_visible()
    row = page.locator("table tbody tr").first
    expect(row).to_be_visible()
    assert int(row.locator("td").nth(1).inner_text()) >= 3                       # at least the three reports just made
    expect(page.locator("path.leaflet-interactive, svg.leaflet-zoom-animated path").first).to_be_attached()  # circle drawn
    expect(row.get_by_role("link", name=re.compile(r"^PAV-"))).to_be_visible()
    row.get_by_role("link", name=re.compile(r"^PAV-")).click()                    # the table leads to the report
    expect(page).to_have_url(re.compile(r"/coordinator/reports/"))
    page.go_back()
    _scan_axe(page)


@only_on
def test_changing_the_settings_changes_the_result_and_hiding_the_layer_keeps_the_table(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/map")
    expect(page.get_by_role("heading", name="Damage hotspots")).to_be_visible(timeout=30000)
    page.get_by_label("Min. reports").fill("50")                                    # nothing can reach 50 reports here
    expect(page.get_by_text("No hotspots at these settings")).to_be_visible(timeout=15000)
    page.get_by_label("Min. reports").fill("3")
    expect(page.locator("table tbody tr").first).to_be_visible(timeout=15000)
    page.get_by_label("Show hotspots").uncheck()
    expect(page.locator("table tbody tr").first).to_be_visible()                    # the ranked list stays for screen readers


@only_on
def test_hotspots_are_for_coordinators_only(new_page):
    if not TEAM[1]:
        pytest.skip("team credentials not configured")
    page = new_page()
    login(page, *TEAM)
    assert _api(page, "/analytics/hotspots").status == 403
    anon = new_page()
    anon.goto(BASE + "/login")
    assert anon.request.get(BASE + "/api/v1/analytics/hotspots").status == 401
