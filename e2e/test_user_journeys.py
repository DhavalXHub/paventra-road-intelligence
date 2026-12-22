"""End-to-end browser journeys for Paventra (Playwright, real Chrome/Chromium).

These tests drive the *running* application - the Vite dev server (or a built preview) in front of
the FastAPI backend - exactly as a person would. They are skipped unless E2E_BASE_URL is set, so a
plain ``pytest`` run of the repository never needs a browser or a running stack.

Prerequisites (see e2e/README.md):
  * backend running with a seeded coordinator and a seeded repair-team user (python -m app.seed)
  * frontend running and proxying /api to the backend
  * generous rate limits on the backend (the suite registers accounts and submits reports)

Environment:
  E2E_BASE_URL              e.g. http://localhost:5173                      (required, else skip)
  E2E_COORDINATOR_EMAIL / E2E_COORDINATOR_PASSWORD
  E2E_TEAM_EMAIL / E2E_TEAM_PASSWORD   (the user attached to the team named in E2E_TEAM_NAME)
  E2E_TEAM_NAME             default "Team Alpha"
  E2E_IMAGE                 road-damage photo to upload (default: sample-test/Road_damage_1_fixed.png)
  E2E_BROWSER_CHANNEL       e.g. "chrome" to use the installed browser instead of Playwright's download
  E2E_AXE_JS                optional path to axe.min.js (npm pack axe-core); enables a full WCAG 2.x A/AA scan
"""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

import pytest

from helpers import (  # noqa: E402  (shared constants and helpers)
    ADMIN, BASE, CITIZEN_PASSWORD, COORD, EVIDENCE, IMAGE, REPO, SKIP_WITHOUT_STACK, TEAM, TEAM_NAME,
    login, settle, submit_report,
)

playwright_sync = pytest.importorskip("playwright.sync_api")
expect = playwright_sync.expect
pytestmark = SKIP_WITHOUT_STACK


def test_00_credentials_configured():
    """Journeys below run in file order and share one report created by the citizen journey."""
    assert CITIZEN_PASSWORD and COORD[1] and TEAM[1], (
        "set E2E_COORDINATOR_PASSWORD and E2E_TEAM_PASSWORD for the seeded accounts")


STATE: dict[str, str] = {}


def test_public_pages_render_without_errors(new_page):
    page = new_page()
    for route, heading in [("/", "Making road damage visible"), ("/report", "Report road damage"),
                           ("/track", "Track road report"), ("/login", "Sign in"),
                           ("/register", "Create Citizen Account"), ("/how-it-works", "How Paventra works"),
                           ("/road-intelligence", "Road Intelligence"), ("/lifecycle", "Report lifecycle")]:
        page.goto(BASE + route)
        expect(page.locator("h1").first).to_contain_text(heading)
    page.goto(BASE + "/definitely-not-a-page")
    expect(page.locator("h1").first).to_contain_text("Page not found")
    assert page.problems == []


@pytest.mark.parametrize("route", ["/coordinator", "/coordinator/reports", "/coordinator/analytics",
                                   "/my-reports", "/team/jobs"])
def test_protected_routes_redirect_anonymous_users_to_login(new_page, route):
    page = new_page()
    page.goto(BASE + route)
    expect(page).to_have_url(re.compile(r"/login$"))


def test_login_failure_shows_error_and_stays_on_login(new_page):
    page = new_page()
    login(page, COORD[0], "definitely-wrong-password", expect_success=False)
    expect(page.get_by_role("alert").or_(page.locator("text=/invalid|incorrect|failed/i")).first).to_be_visible()
    expect(page).to_have_url(re.compile(r"/login$"))


def test_registration_validation_and_duplicate_email(new_page):
    page = new_page()
    email = f"e2e.{uuid.uuid4().hex[:8]}@example.com"
    page.goto(BASE + "/register")
    page.fill("input[type=text]", "E2E Citizen")
    page.fill("input[type=email]", email)
    page.fill("input[type=password]", "short")
    page.click("button[type=submit]")
    expect(page).to_have_url(re.compile(r"/register$"))      # weak password never leaves the form
    page.fill("input[type=password]", CITIZEN_PASSWORD)
    page.click("button[type=submit]")
    expect(page).to_have_url(re.compile(r"/my-reports$"))
    STATE["citizen_email"] = email
    page2 = new_page()                                       # same e-mail again is refused
    page2.goto(BASE + "/register")
    page2.fill("input[type=text]", "Someone Else")
    page2.fill("input[type=email]", email)
    page2.fill("input[type=password]", CITIZEN_PASSWORD)
    page2.click("button[type=submit]")
    expect(page2).to_have_url(re.compile(r"/register$"))
    expect(page2.locator("text=/already|registered|exists/i").first).to_be_visible()


def test_report_flow_blocks_without_photo_and_rejects_wrong_file_type(new_page, tmp_path):
    page = new_page()
    page.goto(BASE + "/report")
    expect(page.get_by_role("button", name="Next: Confirm location")).to_be_disabled()
    bad = tmp_path / "notes.txt"
    bad.write_text("not an image")
    page.set_input_files('input[accept="image/jpeg,image/png,image/webp"]', str(bad))
    expect(page.get_by_text("Please select a JPEG, PNG or WebP image.")).to_be_visible()
    expect(page.get_by_role("button", name="Next: Confirm location")).to_be_disabled()


def test_citizen_reports_damage_and_ai_detects_it(new_page):
    page = new_page()
    login(page, STATE["citizen_email"], CITIZEN_PASSWORD)
    expect(page).to_have_url(re.compile(r"/my-reports$"))
    STATE["ref"] = submit_report(page)
    assert re.fullmatch(r"PAV-[A-Z0-9]{8}", STATE["ref"])
    # with the model loaded the AI box is shown; without it the manual-review path is (both are valid states)
    expect(page.get_by_text("AI preliminary assessment").or_(page.get_by_text("Manual Field Review Path"))).to_be_visible()
    page.goto(f"{BASE}/my-reports")
    expect(page.get_by_text(STATE["ref"])).to_be_visible()
    assert page.problems == []


def test_public_tracking_by_reference_and_unknown_reference(new_page):
    page = new_page()
    page.goto(f"{BASE}/track/{STATE['ref']}")
    expect(page.get_by_text(STATE["ref"]).first).to_be_visible()
    page.goto(f"{BASE}/track")
    page.fill("input[placeholder^='e.g. PAV-']", "PAV-ZZZZZZZZ")
    page.click("button[type=submit]")
    expect(page.get_by_text("Report not found")).to_be_visible()


def test_citizen_cannot_reach_coordinator_or_team_areas(new_page):
    page = new_page()
    login(page, STATE["citizen_email"], CITIZEN_PASSWORD)
    expect(page).to_have_url(re.compile(r"/my-reports$"))
    page.goto(BASE + "/coordinator/reports")
    expect(page).to_have_url(re.compile(r"/my-reports$"))
    page.goto(BASE + "/team/jobs")
    expect(page).to_have_url(re.compile(r"/my-reports$"))


def test_coordinator_triage_assignment_and_status_workflow(new_page):
    page = new_page()
    login(page, *COORD)
    expect(page).to_have_url(re.compile(r"/coordinator$"))
    page.goto(BASE + "/coordinator/reports")
    page.get_by_text(STATE["ref"]).first.click()
    expect(page.locator("h1")).to_contain_text(STATE["ref"])
    # In public/YOLO-disabled mode, coordinator sets manual severity first to trigger fuzzy scoring.
    assess_btn = page.get_by_role("button", name=re.compile(r"^(Verify severity manually|Correct AI assessment)"))
    if assess_btn.is_visible():
        assess_btn.click()
        page.get_by_label("Corrected Severity").select_option("high")
        page.get_by_label("Mandatory Reason for Override *").fill("Coordinator severity review in public mode.")
        page.get_by_role("button", name="Save Human Override").click()
        expect(page.get_by_text("Assessment override recorded successfully")).to_be_visible()
    # automatic or coordinator-assessed explainable fuzzy priority is shown
    expect(page.get_by_text("Why this score")).to_be_visible()
    expect(page.get_by_role("heading", name="AI assessment")).to_be_visible()
    for step in ("Under Review", "Verified"):
        page.get_by_label("New status").select_option(label=step)
        page.get_by_role("button", name="Apply").click()
        expect(page.get_by_text("Status updated successfully")).to_be_visible()
    page.get_by_label("Team", exact=True).select_option(label=TEAM_NAME)
    page.get_by_role("button", name="Assign team").click()
    expect(page.get_by_text("Team assigned successfully")).to_be_visible()
    # map shows the report
    page.goto(BASE + "/coordinator/map")
    expect(page.locator(".leaflet-container")).to_be_visible()
    assert page.problems == []


def test_repair_team_completes_job_with_evidence(new_page):
    page = new_page()
    login(page, *TEAM)
    expect(page).to_have_url(re.compile(r"/team/jobs$"))
    job = page.get_by_role("article", name=f"Work order {STATE['ref']}")
    expect(job).to_be_visible()
    job.get_by_role("button", name="Start On-Site Work").click()
    job.get_by_role("button", name="Submit Completion Evidence").click()
    job.get_by_label(re.compile("Work notes")).fill("Patched with hot mix and compacted.")
    job.locator("input[type=file]").set_input_files(EVIDENCE)
    job.get_by_role("button", name=re.compile("Confirm & Submit")).click()
    expect(job.get_by_text("Pending Verification", exact=True).first).to_be_visible()
    # team users cannot use the coordinator console
    page.goto(BASE + "/coordinator")
    expect(page).not_to_have_url(re.compile(r"/coordinator$"))


def test_coordinator_verifies_completion_and_citizen_sees_resolution(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(f"{BASE}/coordinator/reports")
    page.get_by_text(STATE["ref"]).first.click()
    expect(page.get_by_text("Pending Verification").first).to_be_visible()
    page.get_by_label("New status").select_option(label="Resolved")
    page.get_by_role("button", name="Apply").click()
    expect(page.get_by_text("Status updated successfully")).to_be_visible()
    track = new_page()
    track.goto(f"{BASE}/track/{STATE['ref']}")
    expect(track.get_by_text("Resolved").first).to_be_visible()


def test_coordinator_analytics_and_bda_dashboards_render(new_page):
    page = new_page()
    login(page, *COORD)
    expect(page).to_have_url(re.compile(r"/coordinator$"))
    expect(page.locator("h1")).to_contain_text("Dashboard")
    page.goto(BASE + "/coordinator/analytics")
    expect(page.locator("h1")).to_contain_text("Big Data Analytics")
    page.goto(BASE + "/coordinator/notifications")
    expect(page.locator("h1")).to_contain_text("Notifications")
    page.goto(BASE + "/coordinator/inspections")
    expect(page.locator("h1")).to_contain_text("Road Inspections")
    assert page.problems == []


# --- accessibility regression checks ---------------------------------------------------------------

_A11Y_PROBE = r"""() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); const st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none'; };
  const nameOf = (el) => {
    const lab = el.getAttribute('aria-labelledby');
    if (lab) { const t = lab.split(/\s+/).map(i => document.getElementById(i)?.textContent || '').join(' ').trim(); if (t) return t; }
    if ((el.getAttribute('aria-label') || '').trim()) return el.getAttribute('aria-label').trim();
    if (el.labels && el.labels.length && [...el.labels].some(l => l.textContent.trim())) return 'label';
    const t = (el.textContent || '').trim(); if (t) return t;
    if ((el.getAttribute('title') || '').trim()) return el.getAttribute('title').trim();
    const img = el.querySelector('img[alt]'); if (img && img.alt.trim()) return img.alt.trim();
    return '';
  };
  const unnamed = [...document.querySelectorAll('button, a[href], input:not([type=hidden]):not([type=file]), select, textarea')]
    .filter(visible).filter(el => !nameOf(el)).map(el => el.outerHTML.slice(0, 120));
  return {
    mains: document.querySelectorAll('main, [role=main]').length,
    h1s: [...document.querySelectorAll('h1')].filter(visible).length,
    unnamed,
    noAlt: [...document.querySelectorAll('img')].filter(i => !i.hasAttribute('alt')).map(i => i.outerHTML.slice(0, 120)),
    lang: document.documentElement.lang,
    title: document.title,
  };
}"""

_PUBLIC_ROUTES = ["/", "/report", "/track", "/login", "/register", "/how-it-works", "/road-intelligence",
                  "/lifecycle", "/definitely-not-a-page"]
_COORDINATOR_ROUTES = ["/coordinator", "/coordinator/reports", "/coordinator/inspections", "/coordinator/map",
                       "/coordinator/teams", "/coordinator/analytics", "/coordinator/notifications"]


def _check_page_a11y(page, route):
    page.goto(BASE + route)
    settle(page)
    info = page.evaluate(_A11Y_PROBE)
    assert info["lang"], f"{route}: <html lang> missing"
    assert info["title"].strip(), f"{route}: document title missing"
    assert info["mains"] == 1, f"{route}: expected exactly one main landmark, found {info['mains']}"
    assert info["h1s"] == 1, f"{route}: expected exactly one visible h1, found {info['h1s']}"
    assert not info["unnamed"], f"{route}: controls without an accessible name: {info['unnamed']}"
    assert not info["noAlt"], f"{route}: images without alt: {info['noAlt']}"
    axe_js = os.environ.get("E2E_AXE_JS")
    if axe_js:
        page.add_script_tag(content=Path(axe_js).read_text(encoding="utf-8"))
        res = page.evaluate("axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
        assert not res["violations"], f"{route}: axe violations: " + "; ".join(
            f"{v['id']} ({v['impact']}) {v['nodes'][0]['target']}" for v in res["violations"])


@pytest.mark.parametrize("route", _PUBLIC_ROUTES)
def test_public_pages_meet_basic_accessibility(new_page, route):
    _check_page_a11y(new_page(), route)


@pytest.mark.parametrize("route", _COORDINATOR_ROUTES)
def test_coordinator_pages_meet_basic_accessibility(new_page, route):
    page = new_page()
    login(page, *COORD)
    _check_page_a11y(page, route)


def test_report_detail_and_team_pages_meet_basic_accessibility(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/reports")
    page.get_by_text(STATE["ref"]).first.click()
    expect(page.locator("h1")).to_contain_text(STATE["ref"])
    _check_page_a11y(page, page.url.replace(BASE, ""))
    team = new_page()
    login(team, *TEAM)
    _check_page_a11y(team, "/team/jobs")
    citizen = new_page()
    login(citizen, STATE["citizen_email"], CITIZEN_PASSWORD)
    _check_page_a11y(citizen, "/my-reports")


@pytest.mark.parametrize("tab", ["Executive Overview", "Dataset Intelligence", "Damage Analytics", "Big Data Processing",
                                 "Advanced Insights", "Benchmarking", "Live Analytics", "Data Explorer"])
# The record-level dataset is left out of the public demo edition; E2E_BDA_DATASET=0 says this stack is that edition.
DATASET = os.environ.get("E2E_BDA_DATASET", "1") != "0"
NEEDS_DATASET = ("Advanced Insights", "Data Explorer")


def test_every_analytics_tab_renders_and_is_accessible(new_page, tab):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/analytics")
    page.get_by_role("button", name=tab).click()
    expect(page.get_by_role("button", name=tab)).to_have_attribute("aria-current", "page")
    settle(page)
    assert page.get_by_text("Something went wrong").count() == 0   # ErrorBoundary fallback
    if not DATASET and tab in NEEDS_DATASET:   # a clear note, not an error
        expect(page.get_by_text("is not part of this edition")).to_be_visible()
    info = page.evaluate(_A11Y_PROBE)
    assert not info["unnamed"], f"{tab}: controls without an accessible name: {info['unnamed']}"
    axe_js = os.environ.get("E2E_AXE_JS")
    if axe_js:
        page.add_script_tag(content=Path(axe_js).read_text(encoding="utf-8"))
        res = page.evaluate("axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
        assert not res["violations"], f"{tab}: axe violations: " + "; ".join(
            f"{v['id']} ({v['impact']}) {v['nodes'][0]['target']}" for v in res["violations"])
    assert page.problems == []


@pytest.mark.skipif(not DATASET, reason="the record-level dataset is not part of this edition")
def test_bda_csv_export_downloads_with_authentication(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/analytics")
    page.get_by_role("button", name="Data Explorer").click()
    with page.expect_download(timeout=30000) as dl:
        page.get_by_role("button", name=re.compile("Export CSV")).click()
    download = dl.value
    assert download.suggested_filename == "rdd2022_images.csv"
    text = Path(download.path()).read_text(encoding="utf-8")
    assert text.count("\n") > 1 and "," in text.splitlines()[0]


def test_google_identity_script_is_not_loaded_unless_google_login_is_enabled(new_page):
    page = new_page()
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.goto(BASE + "/")
    page.goto(BASE + "/login")
    settle(page)
    cfg = page.evaluate("fetch('/api/v1/auth/config').then(r => r.json())")
    if not cfg.get("google_enabled"):
        assert not [u for u in requests if "accounts.google.com" in u]
