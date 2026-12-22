"""Playwright fixtures shared by the E2E suites."""
import os

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        channel = os.environ.get("E2E_BROWSER_CHANNEL") or None
        b = p.chromium.launch(channel=channel)
        yield b
        b.close()


@pytest.fixture()
def new_page(browser):
    contexts = []

    def make(geo: bool = True):
        # axe-core is injected as an inline script, which the site's strict CSP rightly blocks, so the test browser
        # skips the policy only when it is asked to run axe.
        kwargs = dict(viewport={"width": 1280, "height": 900}, bypass_csp=bool(os.environ.get("E2E_AXE_JS")))
        if geo:
            kwargs.update(geolocation={"latitude": 12.9716, "longitude": 77.5946}, permissions=["geolocation"])
        ctx = browser.new_context(**kwargs)
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.problems = []  # uncaught JS errors and 5xx responses observed on this page
        page.on("pageerror", lambda e: page.problems.append(f"pageerror: {e}"))
        page.on("response", lambda r: page.problems.append(f"{r.status} {r.url}") if r.status >= 500 else None)
        return page

    yield make
    for c in contexts:
        c.close()


