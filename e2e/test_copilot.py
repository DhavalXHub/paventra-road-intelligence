"""AI Copilot in the browser.

Two modes, chosen by the stack under test:
  * Copilot OFF (the default stack, E2E_COPILOT_ENABLED unset): proves the feature is invisible and the API
    answers 404, so the original site is unchanged.
  * Copilot ON (E2E_COPILOT_ENABLED=1; backend started with AI_COPILOT_ENABLED=true, the corpus ingested via
    `python -m app.services.copilot.cli ingest`, and LLM_PROVIDER=openai_compatible pointing at
    e2e/fake_llm_server.py): drives the page and the report panel and checks that roles are enforced.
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

ON = os.environ.get("E2E_COPILOT_ENABLED") == "1"
only_on = pytest.mark.skipif(not ON, reason="needs a stack started with AI_COPILOT_ENABLED=true")
only_off = pytest.mark.skipif(ON, reason="checks the default (feature off) stack")


def _token(page) -> str:
    return page.evaluate("localStorage.getItem('access_token')")


def _api(page, method: str, path: str, **kw):
    return page.request.fetch(BASE + "/api/v1" + path, method=method,
                              headers={"Authorization": f"Bearer {_token(page)}"}, **kw)


def _scan_axe(page):
    axe_js = os.environ.get("E2E_AXE_JS")
    if axe_js:
        page.add_script_tag(content=Path(axe_js).read_text(encoding="utf-8"))
        res = page.evaluate("axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
        assert not res["violations"], "axe: " + "; ".join(f"{v['id']} {v['nodes'][0]['target']}" for v in res["violations"])


def _first_report_id(page) -> str:
    items = _api(page, "GET", "/reports?page_size=5").json()
    items = items["items"] if isinstance(items, dict) else items
    return items[0]["id"]


# ---------------------------------------------------------------- feature OFF: nothing changes

@only_off
def test_with_the_feature_off_it_is_invisible_and_the_api_says_404(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator")
    expect(page.get_by_role("navigation").first.get_by_role("link", name="Reports", exact=True)).to_be_visible()
    expect(page.get_by_role("navigation").first.get_by_role("link", name="Copilot")).to_have_count(0)
    page.goto(BASE + "/coordinator/copilot")
    expect(page.get_by_text("The AI Copilot is switched off")).to_be_visible()
    assert _api(page, "GET", "/copilot/status").json() == {"enabled": False}
    assert _api(page, "GET", "/copilot/documents").status == 404
    assert _api(page, "POST", "/copilot/ask", data={"question": "crack sealing"}).status in (404, 415, 422)


# ---------------------------------------------------------------- feature ON

@only_on
def test_coordinator_asks_a_question_and_gets_a_cited_answer(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator")
    page.get_by_role("navigation").first.get_by_role("link", name="Copilot").click()
    expect(page.get_by_role("heading", name="AI Copilot", level=1)).to_be_visible()
    expect(page.get_by_text(re.compile(r"\d+ document\(s\)"))).to_be_visible()
    _scan_axe(page)
    page.get_by_label("Your question").fill("What is the purpose of a backer rod in crack sealing?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text("Answered from sources")).to_be_visible(timeout=30000)
    expect(page.locator("sup", has_text="S1").first).to_be_visible()                # citation badge in the text
    expect(page.get_by_role("heading", name="Sources").or_(page.get_by_text("Sources", exact=True)).first).to_be_visible()
    expect(page.locator("ol li", has_text="FHWA-RD-99-147").first).to_be_visible()   # the source document is named
    # The model may or may not add advice beyond the sources; if it does, the interface must label it as such.
    body = page.locator("main").inner_text()
    if "Suggestion" in body:
        expect(page.get_by_text("Suggestion — not stated in the sources")).to_be_visible()
    _scan_axe(page)


@only_on
def test_off_topic_and_unsupported_questions_are_refused_not_invented(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/copilot")
    page.get_by_label("Your question").fill("What is a good recipe for chocolate cake?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text("Nothing relevant found").first).to_be_visible(timeout=30000)
    expect(page.get_by_text("Sources", exact=True)).to_have_count(0)
    page.get_by_label("Your question").fill("What bitumen penetration grade should be used for crack sealing?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text(re.compile("Not enough information|Nothing relevant found")).first).to_be_visible(timeout=30000)


@only_on
def test_report_panel_drafts_a_work_order_that_needs_review_and_keeps_the_official_priority(new_page):
    page = new_page()
    submit_report(page)
    login(page, *COORD)
    rid = _first_report_id(page)
    report = _api(page, "GET", f"/reports/{rid}").json()
    page.goto(BASE + f"/coordinator/reports/{rid}")
    expect(page.get_by_text("AI Copilot")).to_be_visible()
    page.get_by_role("button", name="Draft work order").click()
    expect(page.get_by_text("Draft — requires coordinator review")).to_be_visible(timeout=30000)
    expect(page.get_by_text("Nothing has been saved, assigned or approved")).to_be_visible()
    expect(page.get_by_text("For coordinator review").first).to_be_visible()          # uncertainties are listed
    shown = page.get_by_text("Official priority (fuzzy engine)").locator("xpath=following-sibling::dd").inner_text()
    if report.get("priority_score") is not None:
        assert shown.startswith(str(round(report["priority_score"], 1)).rstrip("0").rstrip(".")), (shown, report["priority_score"])
    # drafting must not have changed the report or assigned anyone
    after = _api(page, "GET", f"/reports/{rid}").json()
    assert after["status"] == report["status"] and after.get("priority_score") == report.get("priority_score")
    page.get_by_label("Ask about this report").fill("How should the damaged area be prepared before patching?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text(re.compile("Answered from sources|Nothing relevant found|Not enough information")).first).to_be_visible(timeout=30000)
    _scan_axe(page)


@only_on
def test_adding_the_same_document_twice_is_reported_as_already_present(new_page):
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator/copilot")
    pdf = next(Path(__file__).resolve().parent.parent.glob("knowledge/corpus/*.pdf"))
    page.set_input_files('input[aria-label="Upload a document"]', str(pdf))
    expect(page.get_by_text("That document is already in the knowledge base.")).to_be_visible(timeout=60000)
    expect(page.get_by_role("button", name=re.compile("^Remove"))).to_have_count(0)  # removal is admin-only


@only_on
def test_other_roles_cannot_use_the_copilot(new_page):
    team_pw = TEAM[1]
    if not team_pw:
        pytest.skip("team credentials not configured")
    page = new_page()
    login(page, *TEAM)
    page.goto(BASE + "/coordinator/copilot")
    expect(page).to_have_url(re.compile(r"/team/jobs$"))
    assert _api(page, "GET", "/copilot/status").status == 403
    assert _api(page, "POST", "/copilot/ask", data='{"question":"crack sealing"}',).status in (403, 415)
    anon = new_page()
    anon.goto(BASE + "/coordinator/copilot")
    expect(anon).to_have_url(re.compile(r"/login$"))
