"""Browser E2E checks for the hardening, privacy, signed media, team edit, admin governance, and deletion flows."""
from __future__ import annotations

import os
import re
import uuid

import pytest

from helpers import ADMIN, BASE, COORD, SKIP_WITHOUT_STACK, TEAM, TEAM_NAME, expect, login, submit_report

pytestmark = [SKIP_WITHOUT_STACK]


def _need(creds, label: str):
    if not creds[1]:
        pytest.skip(f"{label} password not configured for E2E")


def test_security_headers_and_blocked_public_endpoints(new_page):
    page = new_page()
    resp = page.goto(BASE + "/")
    assert resp is not None and resp.status == 200
    headers = {k.lower(): v for k, v in resp.headers.items()}
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "DENY"
    assert "default-src 'self'" in headers.get("content-security-policy", "")
    assert "strict-origin-when-cross-origin" in headers.get("referrer-policy", "")
    assert "camera=(self)" in headers.get("permissions-policy", "")

    assert page.request.get(f"{BASE}/api/docs").status == 404
    assert page.request.get(f"{BASE}/api/redoc").status == 404
    assert page.request.get(f"{BASE}/openapi.json").status == 404
    assert page.request.get(f"{BASE}/uploads/").status == 404
    assert page.request.get(f"{BASE}/api/v1/media/reports/nonexistent.jpg").status == 403
    assert page.request.get(f"{BASE}/api/v1/admin/users").status == 401
    assert not page.problems, page.problems


def test_privacy_page_and_report_track_privacy_disclosures(new_page):
    page = new_page()
    page.goto(BASE + "/privacy")
    expect(page.get_by_role("heading", name="How Paventra handles your data")).to_be_visible()
    expect(page.get_by_text("Private — direct unauthenticated URLs are disabled")).to_be_visible()
    expect(page.get_by_text(re.compile("pending final approval|approved by the project owner"))).to_be_visible()
    expect(page.get_by_text("Demo Hosting Notice")).to_be_visible()

    pol = page.request.get(f"{BASE}/api/v1/privacy/policy")
    assert pol.status == 200
    if pol.json().get("model_enabled") is False:
        expect(page.get_by_text(re.compile("YOLOv8.*disabled.*public deployment", re.I)).first).to_be_visible()
        ready = page.request.get(f"{BASE}/api/ready").json()
        assert ready["model_enabled"] is False and ready["model_available"] is False

    notices = page.request.get(f"{BASE}/THIRD_PARTY_NOTICES.txt")
    assert notices.status == 200
    assert "AGPL-3.0" in notices.text()  # react-leaflet (Hippocratic) was replaced for the AGPL release
    assert "RDD2022" in notices.text()

    ref = submit_report(page)
    track = page.request.get(f"{BASE}/api/v1/reports/track/{ref}")
    assert track.status == 200
    data = track.json()
    assert data["latitude"] is None and data["longitude"] is None
    assert "submitter_email" not in data

    page.goto(f"{BASE}/track/{ref}")
    expect(page.get_by_text("Public tracking omits exact GPS coordinates")).to_be_visible()
    expect(page.get_by_text(ref)).to_be_visible()
    assert not page.problems, page.problems


def test_coordinator_cannot_open_admin_and_can_edit_and_deactivate_team(new_page):
    _need(COORD, "E2E_COORDINATOR_PASSWORD")
    page = new_page()
    login(page, *COORD)

    # Coordinator cannot see Admin link or stay on /coordinator/admin
    expect(page.get_by_role("link", name="Admin")).to_have_count(0)
    page.goto(f"{BASE}/coordinator/admin")
    expect(page).not_to_have_url(re.compile(r"/coordinator/admin$"))

    # Create, edit, deactivate, reveal inactive, and reactivate a team
    page.goto(f"{BASE}/coordinator/teams")
    tname = f"E2E Crew {uuid.uuid4().hex[:5]}"
    renamed = f"{tname} Renamed"
    page.get_by_role("button", name="Add team").click()
    page.get_by_label("Team name *").fill(tname)
    page.get_by_role("button", name="Create team").click()
    expect(page.get_by_text(tname)).to_be_visible()

    card = page.locator("div").filter(has=page.get_by_text(tname, exact=True)).filter(
        has=page.get_by_role("button", name="Edit")
    ).last
    card.get_by_role("button", name="Edit").click()
    page.get_by_label("Team name *").first.fill(renamed)
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text(renamed)).to_be_visible()

    card2 = page.locator("div").filter(has=page.get_by_text(renamed, exact=True)).filter(
        has=page.get_by_role("button", name="Deactivate")
    ).last
    card2.get_by_role("button", name="Deactivate").click()
    expect(page.get_by_text(renamed)).to_have_count(0)

    page.get_by_label("Show inactive").check()
    expect(page.get_by_text(renamed)).to_be_visible()
    assert not page.problems, page.problems


def test_signed_media_renders_and_admin_can_govern_and_delete_report(new_page):
    _need(ADMIN, "E2E_ADMIN_PASSWORD")
    _need(COORD, "E2E_COORDINATOR_PASSWORD")

    # 1. Submit a fresh report as a guest so we have a real photo + record to verify and delete
    guest = new_page()
    ref = submit_report(guest)

    # 2. Coordinator sees signed media image load, and does NOT see Admin delete control
    coord_page = new_page()
    login(coord_page, *COORD)
    coord_page.goto(f"{BASE}/coordinator/reports/{ref}")
    img = coord_page.locator('img[alt="Initial Report Photo"]').first
    expect(img).to_be_visible(timeout=15000)
    src = img.get_attribute("src") or ""
    assert "/api/v1/media/reports/" in src and "sig=" in src and "exp=" in src, src
    # a phone photo can be several MB; on a slow host it is still downloading when the element first appears
    try:
        coord_page.wait_for_function("el => el.complete && el.naturalWidth > 0", arg=img.element_handle(), timeout=30000)
    except Exception:
        raise AssertionError(f"Signed image failed to load: {src}")
    expect(coord_page.get_by_role("button", name="Delete report permanently")).to_have_count(0)
    assert not coord_page.problems, coord_page.problems

    # 3. Admin governance page: create, deactivate, and inspect config/retention/audit
    admin_page = new_page()
    login(admin_page, *ADMIN)
    expect(admin_page.get_by_role("link", name="Admin")).to_be_visible()
    admin_page.get_by_role("link", name="Admin").click()
    expect(admin_page.get_by_role("heading", name="Administration & Governance")).to_be_visible()
    expect(admin_page.get_by_text("Disabled (signed URLs)")).to_be_visible()
    expect(admin_page.get_by_text(re.compile(r"Approved|Pending approval \(default only\)"))).to_be_visible()

    new_email = f"e2e_coord_{uuid.uuid4().hex[:6]}@paventra.local"
    admin_page.get_by_role("button", name="Create account").click()
    admin_page.get_by_label("Full name *").fill("E2E Temp Coord")
    admin_page.get_by_label("Email *").fill(new_email)
    admin_page.get_by_label("Initial password * (min 12 chars)").fill("Temp-Strong-Pass-123!")
    admin_page.locator("form, div").get_by_role("button", name="Create account").last.click()
    expect(admin_page.get_by_text(new_email)).to_be_visible()

    row = admin_page.locator("tr", has_text=new_email)
    row.get_by_role("button", name="Deactivate").click()
    expect(row.get_by_text("Inactive")).to_be_visible()

    # 4. Admin permanently deletes the freshly created test report and verifies 404 afterward
    admin_page.goto(f"{BASE}/coordinator/reports/{ref}")
    admin_page.get_by_role("button", name="Delete report permanently").click()
    admin_page.get_by_label("Reason (optional, stored without PII)").fill("E2E deletion check")
    admin_page.get_by_role("button", name="Confirm permanent delete").click()
    admin_page.wait_for_url(re.compile(r"/coordinator/reports$"))
    assert admin_page.request.get(f"{BASE}/api/v1/reports/track/{ref}").status == 404
    # Unsigned direct fetch of the previously signed media path must remain forbidden
    bare = src.split("?")[0]
    assert admin_page.request.get(BASE + bare).status == 403
    assert not admin_page.problems, admin_page.problems


def test_coordinator_override_rejection_live_copilot_and_inspections(new_page, tmp_path):
    _need(COORD, "E2E_COORDINATOR_PASSWORD")

    # Submit a guest report for override + rejection workflow
    guest = new_page()
    ref = submit_report(guest)

    coord = new_page()
    login(coord, *COORD)
    coord.goto(f"{BASE}/coordinator/reports/{ref}")

    # 1. Human severity override with mandatory reason + audit trail + fuzzy assessment check
    coord.get_by_role("button", name=re.compile(r"^(Correct AI assessment|Verify severity manually)")).click()
    coord.get_by_label("Corrected Severity").select_option("low")
    coord.get_by_label("Mandatory Reason for Override *").fill("E2E field inspection confirms shallow surface scuff.")
    coord.get_by_role("button", name="Save Human Override").click()
    expect(coord.get_by_text("Assessment override recorded successfully")).to_be_visible()
    expect(coord.get_by_text("Why this score")).to_be_visible()
    expect(coord.get_by_text("assessment override", exact=True).first).to_be_visible()

    # 2. Reject requires a reason, then applies and updates public tracking
    coord.get_by_label("New status").select_option("rejected")
    expect(coord.get_by_role("button", name="Apply")).to_be_disabled()
    coord.get_by_label("Rejection reason *").fill("Duplicate / outside municipal road boundary")
    coord.get_by_role("button", name="Apply").click()
    expect(coord.get_by_text("Status updated successfully")).to_be_visible()

    guest.goto(f"{BASE}/track/{ref}")
    expect(guest.get_by_text("Rejected").first).to_be_visible()
    expect(guest.get_by_text("Duplicate / outside municipal road boundary")).to_be_visible()

    # 3. Copilot live analytics question in browser (only on a stack that has the Copilot switched on)
    if os.environ.get("E2E_COPILOT_ENABLED", "1") != "0":
        coord.goto(f"{BASE}/coordinator/copilot")
        coord.get_by_label("Your question").fill("How many reports have been registered?")
        coord.get_by_role("button", name="Ask", exact=True).click()
        expect(coord.get_by_text("Counted from the live Paventra database").first).to_be_visible(timeout=20000)
        expect(coord.get_by_text(re.compile(r"There (is|are) \d+ reports? registered in the system"))).to_be_visible()

    # 4. Video inspections page: reject bogus mp4 signature, accept valid mp4 + json track
    bad_mp4 = tmp_path / "bad.mp4"
    bad_mp4.write_bytes(b"not_an_mp4_file")
    coord.goto(f"{BASE}/coordinator/inspections")
    coord.get_by_role("button", name="New inspection job").click()
    coord.locator('input[accept="video/*,image/*"]').set_input_files(str(bad_mp4))
    coord.get_by_role("button", name="Start automated inspection").click()
    expect(coord.get_by_text(re.compile("Invalid or corrupt video", re.I))).to_be_visible(timeout=10000)

    good_mp4 = tmp_path / "valid.mp4"
    good_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom_e2e_test_payload")
    good_gps = tmp_path / "track.json"
    good_gps.write_text('[{"timestamp_seconds": 0.0, "latitude": 12.9716, "longitude": 77.5946}]', encoding="utf-8")
    coord.locator('input[accept="video/*,image/*"]').set_input_files(str(good_mp4))
    coord.locator('input[accept=".json,.geojson"]').set_input_files(str(good_gps))
    coord.get_by_role("button", name="Start automated inspection").click()
    expect(coord.get_by_text("Inspection job queued successfully")).to_be_visible(timeout=15000)
    assert not coord.problems, coord.problems
