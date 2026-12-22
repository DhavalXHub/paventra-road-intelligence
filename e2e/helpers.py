"""Shared constants and helpers for the browser E2E suites (see test_user_journeys.py for the setup)."""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")
expect = playwright_sync.expect

BASE = os.environ.get("E2E_BASE_URL", "").rstrip("/")
SKIP_WITHOUT_STACK = pytest.mark.skipif(not BASE, reason="E2E_BASE_URL not set; E2E suite needs a running stack")

REPO = Path(__file__).resolve().parent.parent
IMAGE = os.environ.get("E2E_IMAGE") or str(REPO / "sample-test" / "Road_damage_1_fixed.png")
EVIDENCE = str(REPO / "sample-test" / "Road_damage_2_fixed.png")
COORD = (os.environ.get("E2E_COORDINATOR_EMAIL", "coordinator@paventra.local"),
         os.environ.get("E2E_COORDINATOR_PASSWORD", ""))
TEAM = (os.environ.get("E2E_TEAM_EMAIL", "team.alpha@paventra.local"), os.environ.get("E2E_TEAM_PASSWORD", ""))
TEAM_NAME = os.environ.get("E2E_TEAM_NAME", "Team Alpha")
CITIZEN_PASSWORD = "Citizen-Pass-" + uuid.uuid4().hex[:6]



ADMIN = (os.environ.get("E2E_ADMIN_EMAIL", "admin@paventra.local"), os.environ.get("E2E_ADMIN_PASSWORD", ""))

def settle(page, quiet_ms: int = 800) -> None:
    """Wait until the page has finished loading and rendered its heading.

    Playwright's "networkidle" never happens on a signed-in page: the live notification stream stays open on purpose.
    """
    page.wait_for_load_state("load")
    page.locator("h1").first.wait_for(state="visible")
    page.wait_for_timeout(quiet_ms)


def login(page, email: str, password: str, expect_success: bool = True):
    page.goto(f"{BASE}/login")
    page.fill("input[type=email]", email)
    page.fill("input[type=password]", password)
    page.click("button[type=submit]")
    if expect_success:  # navigating away before the token is stored would abort the sign-in
        page.wait_for_url(re.compile(r"/(coordinator|my-reports|team/jobs)$"))


def submit_report(page, image: str = IMAGE) -> str:
    page.goto(f"{BASE}/report")
    page.set_input_files('input[accept="image/jpeg,image/png,image/webp"]', image)
    page.get_by_role("button", name="Next: Confirm location").click()
    # the picker requests the device position on mount; the browser context grants a fixed one
    review = page.get_by_role("button", name=re.compile("Review"))
    expect(review).to_be_enabled(timeout=15000)
    review.click()
    page.get_by_role("button", name="Submit report").click()
    page.wait_for_selector("text=Report submitted", timeout=120000)
    return page.locator("p.font-mono").first.inner_text().strip()


