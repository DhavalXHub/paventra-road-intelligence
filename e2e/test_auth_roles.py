"""Authentication, session and role-based navigation, tested per role in a real browser.

Roles: anonymous visitor, citizen, coordinator, repair team and admin. Admin tests need
E2E_ADMIN_PASSWORD (seed with SEED_ADMIN_PASSWORD) and are skipped without it. Nothing here weakens
authentication: every session starts with a real sign-in through the login form.
"""
from __future__ import annotations

import re
import uuid

import pytest

from helpers import ADMIN, BASE, COORD, SKIP_WITHOUT_STACK, TEAM, login

playwright_sync = pytest.importorskip("playwright.sync_api")
expect = playwright_sync.expect
pytestmark = SKIP_WITHOUT_STACK

CITIZEN_PW = "Citizen-Pass-" + uuid.uuid4().hex[:6]
CITIZEN = [f"roles.{uuid.uuid4().hex[:8]}@example.com", CITIZEN_PW]

COORDINATOR_AREAS = ["/coordinator", "/coordinator/reports", "/coordinator/inspections", "/coordinator/map",
                     "/coordinator/teams", "/coordinator/analytics", "/coordinator/notifications"]
STAFF_NAV = ["Dashboard", "Reports", "Inspections", "Map", "Teams", "Analytics"]

ROLES = {  # role -> (credentials, landing page, areas it may open, areas it may NOT open)
    "coordinator": (COORD, r"/coordinator$", COORDINATOR_AREAS + ["/team/jobs"], []),
    "repair_team": (TEAM, r"/team/jobs$", ["/team/jobs", "/my-reports"], COORDINATOR_AREAS),
    "admin": (ADMIN, r"/coordinator$", COORDINATOR_AREAS + ["/team/jobs"], []),
}


def _skip_if_no_password(creds):
    if not creds[1]:
        pytest.skip("credentials for this role are not configured")


@pytest.fixture(scope="module", autouse=True)
def register_citizen(browser):
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(f"{BASE}/register")
    page.fill("input[type=text]", "Roles Citizen")
    page.fill("input[type=email]", CITIZEN[0])
    page.fill("input[type=password]", CITIZEN[1])
    page.click("button[type=submit]")
    page.wait_for_url(re.compile(r"/my-reports$"))
    ctx.close()


# ---------------------------------------------------------------- anonymous visitors

def test_public_navigation_offers_guest_reporting_tracking_and_sign_in(new_page):
    page = new_page()
    page.goto(BASE + "/")
    nav = page.get_by_role("banner")
    for label, href in [("Report", "/report"), ("Track", "/track"), ("Sign in", "/login")]:
        expect(nav.get_by_role("link", name=re.compile(label, re.I)).first).to_be_visible()
    # staff areas are not advertised to visitors, but guests keep full access to the public workflow
    assert page.locator('header a[href^="/coordinator"], header a[href^="/team"]').count() == 0
    page.goto(BASE + "/report")
    expect(page.locator("h1")).to_contain_text("Report road damage")      # guest reporting needs no account
    page.goto(BASE + "/track")
    expect(page.locator("h1")).to_contain_text("Track road report")        # guest tracking needs no account


def test_login_page_google_button_reflects_the_server_configuration(new_page):
    page = new_page()
    page.goto(BASE + "/login")
    cfg = page.evaluate("fetch('/api/v1/auth/config').then(r => r.json())")
    if cfg["google_enabled"]:
        assert cfg["google_client_id"] and cfg["google_client_id"].endswith(".apps.googleusercontent.com")
        expect(page.get_by_text("Unconfigured")).to_have_count(0)
        # the Google script is requested only now that sign-in is enabled
        page.wait_for_function("() => !!document.getElementById('google-identity-services')")
    else:
        expect(page.get_by_text("Unconfigured")).to_have_count(0)
        expect(page.get_by_role("button", name=re.compile("Continue with Google"))).to_have_count(0)
        expect(page.get_by_text("Google OAuth is not configured on this deployment.")).to_have_count(0)
    # email sign-in is available either way
    expect(page.get_by_role("button", name=re.compile("Sign in", re.I)).last).to_be_visible()


def test_wrong_password_and_unknown_user_give_the_same_message_and_no_session(new_page):
    page = new_page()
    for email, pw in [(COORD[0], "wrong-password-123"), ("nobody@example.com", "wrong-password-123")]:
        login(page, email, pw, expect_success=False)
        expect(page.get_by_text("Invalid credentials")).to_be_visible()
        assert page.evaluate("localStorage.getItem('access_token')") is None
        expect(page).to_have_url(re.compile(r"/login$"))


# ---------------------------------------------------------------- citizen

def test_citizen_session_navigation_and_logout(new_page):
    page = new_page()
    login(page, *CITIZEN)
    expect(page.locator("h1")).to_contain_text("Welcome back")
    # header offers the citizen's own area, not the staff consoles
    expect(page.get_by_role("banner").get_by_role("link", name=re.compile("My Reports", re.I)).first).to_be_visible()
    assert page.locator('header a[href^="/coordinator"], header a[href^="/team"]').count() == 0
    # session persists across reload and a second tab of the same browser profile
    page.reload()
    expect(page.locator("h1")).to_contain_text("Welcome back")
    other = page.context.new_page()
    other.goto(BASE + "/my-reports")
    expect(other.locator("h1")).to_contain_text("Welcome back")
    other.close()
    # staff areas bounce back to the citizen's own page
    for route in ["/coordinator", "/coordinator/analytics", "/team/jobs"]:
        page.goto(BASE + route)
        expect(page).to_have_url(re.compile(r"/my-reports$"))
    _logout_and_check_protection(page, "/my-reports")


# ---------------------------------------------------------------- staff roles

@pytest.mark.parametrize("role", list(ROLES))
def test_staff_login_lands_on_the_role_home_and_shows_role_navigation(new_page, role):
    creds, landing, _, _ = ROLES[role]
    _skip_if_no_password(creds)
    page = new_page()
    login(page, *creds)
    expect(page).to_have_url(re.compile(landing))
    # the public header on the home page links to the role's own console
    page.goto(BASE + "/")
    target = "/team/jobs" if role == "repair_team" else "/coordinator"
    expect(page.locator(f'header a[href="{target}"]').first).to_be_visible()
    if role == "repair_team":
        page.goto(BASE + "/team/jobs")
        expect(page.locator("h1")).to_contain_text("Work Orders")
        expect(page.get_by_role("button", name="Sign out")).to_be_visible()
    else:
        page.goto(BASE + "/coordinator")
        side = page.get_by_role("navigation").first
        for label in STAFF_NAV:
            expect(side.get_by_role("link", name=label, exact=True)).to_be_visible()
        expect(page.get_by_role("banner").get_by_role("link", name="Notifications")).to_be_visible()


@pytest.mark.parametrize("role", list(ROLES))
def test_staff_authorization_matrix_in_the_browser(new_page, role):
    creds, _, allowed, forbidden = ROLES[role]
    _skip_if_no_password(creds)
    page = new_page()
    login(page, *creds)
    for route in allowed:
        page.goto(BASE + route)
        page.wait_for_load_state("networkidle")
        expect(page).to_have_url(re.compile(re.escape(route) + r"$"))
        expect(page.locator("h1").first).to_be_visible()
    for route in forbidden:
        page.goto(BASE + route)
        page.wait_for_load_state("networkidle")
        assert not page.url.endswith(route), f"{role} reached {route}"
        # a repair-team user is sent to its own console, not left on a page of another role
        if role == "repair_team":
            expect(page).to_have_url(re.compile(r"/team/jobs$"))


@pytest.mark.parametrize("role", list(ROLES))
def test_staff_session_persists_and_logout_ends_it(new_page, role):
    creds, landing, _, _ = ROLES[role]
    _skip_if_no_password(creds)
    page = new_page()
    login(page, *creds)
    page.reload()
    expect(page).to_have_url(re.compile(landing))
    page.goto(BASE + "/")                                  # a full page load restores the session from storage
    expect(page.locator('header a[href="/team/jobs"], header a[href="/coordinator"]').first).to_be_visible()
    _logout_and_check_protection(page, "/team/jobs" if role == "repair_team" else "/coordinator")


@pytest.mark.parametrize("role,link,badge", [("coordinator", "Coordinator console", "Coordinator"),
                                              ("repair_team", "Repair work orders", "Repair Team"),
                                              ("admin", "Coordinator console", "Admin")])
def test_staff_who_open_their_citizen_page_can_get_back_to_their_console(new_page, role, link, badge):
    """Regression: a repair-team user bounced from a coordinator URL used to land on a citizen page with
    no way back to their work orders, which looked like the Repair Team role had disappeared."""
    creds = ROLES[role][0]
    _skip_if_no_password(creds)
    page = new_page()
    login(page, *creds)
    page.goto(BASE + "/my-reports")
    expect(page.get_by_role("navigation").get_by_role("link", name=link)).to_be_visible()
    expect(page.get_by_text(badge, exact=True).first).to_be_visible()
    expect(page.get_by_text("Verified Citizen")).to_have_count(0)


def test_tokens_issued_to_one_role_cannot_be_used_for_another_roles_api(new_page):
    page = new_page()
    login(page, *CITIZEN)
    token = page.evaluate("localStorage.getItem('access_token')")
    for path, status in [("/api/v1/analytics/summary", 403), ("/api/v1/reports", 403), ("/api/v1/teams/my-jobs", 403),
                         ("/api/v1/bda/dataset-summary", 403), ("/api/v1/reports/mine", 200)]:
        resp = page.request.get(BASE + path, headers={"Authorization": f"Bearer {token}"})
        assert resp.status == status, (path, resp.status)


# ---------------------------------------------------------------- session expiry

def test_an_expired_or_invalid_session_mid_use_returns_the_user_to_sign_in(new_page):
    """Regression: a 401 on an authenticated request cleared storage but left the UI signed in, so a
    coordinator whose token stopped being valid (token expiry, or an API restart with a new signing key)
    kept seeing the console with failing panels instead of being asked to sign in again."""
    page = new_page()
    login(page, *COORD)
    page.goto(BASE + "/coordinator")
    expect(page.locator("h1")).to_contain_text("Dashboard")
    page.evaluate("localStorage.setItem('access_token', 'not.a.valid.token')")
    page.get_by_role("navigation").first.get_by_role("link", name="Reports", exact=True).click()     # client-side navigation
    expect(page).to_have_url(re.compile(r"/login"))
    expect(page.get_by_text(re.compile("session (has )?expired", re.I))).to_be_visible()
    assert page.evaluate("localStorage.getItem('access_token')") is None
    login(page, *COORD, expect_success=False)                                    # signing in again works ...
    expect(page).to_have_url(re.compile(r"/coordinator/reports$"))               # ... and returns to where they were


def test_a_stale_token_on_first_load_shows_public_navigation_not_a_broken_console(new_page):
    page = new_page()
    page.goto(BASE + "/login")
    page.evaluate("localStorage.setItem('access_token', 'stale'); localStorage.setItem('user_role', 'coordinator')")
    page.goto(BASE + "/coordinator")
    expect(page).to_have_url(re.compile(r"/login$"))
    assert page.evaluate("localStorage.getItem('user_role')") is None


def _logout_and_check_protection(page, protected_route):
    page.goto(BASE + protected_route)
    page.get_by_role("button", name=re.compile("Sign out|Log out", re.I)).first.click()
    expect(page).to_have_url(re.compile(r"/($|login)"))
    assert page.evaluate("localStorage.getItem('access_token')") is None
    page.goto(BASE + protected_route)
    expect(page).to_have_url(re.compile(r"/login$"))
    page.go_back()                                    # the back button must not resurrect the old session
    page.wait_for_load_state("networkidle")
    assert page.evaluate("localStorage.getItem('access_token')") is None
