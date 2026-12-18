"""The Content-Security-Policy must allow Google's sign-in button only when Google sign-in is on."""
from app.main import build_csp, opener_policy


def test_csp_without_google_allows_no_google_hosts():
    csp = build_csp(False)
    assert "google" not in csp
    assert "frame-src 'none'" in csp and "script-src 'self'" in csp


def test_csp_with_google_allows_exactly_what_the_button_needs():
    csp = build_csp(True)
    assert "script-src 'self' https://accounts.google.com/gsi/client" in csp
    assert "frame-src https://accounts.google.com/gsi/" in csp          # the button is an iframe
    assert "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style" in csp
    assert "https://oauth2.googleapis.com" in csp
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp  # nothing else was loosened


def test_opener_policy_keeps_strict_isolation_unless_google_popup_needs_a_link_back():
    assert opener_policy(False) == "same-origin"
    assert opener_policy(True) == "same-origin-allow-popups"   # never "unsafe-none"
