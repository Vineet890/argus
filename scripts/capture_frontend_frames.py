"""Capture frontend frames + console transcript + demo socket proof.

Drives a real system browser (Edge/Chrome via Playwright, never downloads a
binary) against the dev servers. Writes PNGs + JSON into
assets/reference/out/ (gitignored).

Usage:
  uv run python scripts/capture_frontend_frames.py
Requires: API on :8000, Vite on :5173 (live) and :5174 (demo).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT = REPO_ROOT / "assets" / "reference" / "out"
LIVE = "http://localhost:5173"
DEMO = "http://localhost:5174"
API = "http://localhost:8000"

CONSOLE_INIT = """
window.__con = [];
for (const k of ['log','info','warn','error']) {
  const o = console[k].bind(console);
  console[k] = (...a) => {
    window.__con.push(k + ': ' + a.map(x => {
      try { return typeof x === 'object' ? JSON.stringify(x) : String(x); }
      catch { return '?'; }
    }).join(' '));
    o(...a);
  };
}
"""


def _wait(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if urllib.request.urlopen(url, timeout=2).status == 200:
                return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError(f"server not up: {url}")


def _launch(pw):
    for channel in ("msedge", "chrome"):
        try:
            return pw.chromium.launch(channel=channel)
        except Exception:
            continue
    sys.exit("STOP: no system browser channel (msedge/chrome).")


def _snap(page, name: str) -> None:
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)
    print(f"frame: {name}.png")


def _theme(page, dark: bool) -> None:
    page.evaluate(f"document.documentElement.classList.toggle('dark', {str(dark).lower()})")
    page.wait_for_timeout(250)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    _wait(LIVE)
    _wait(DEMO)
    from playwright.sync_api import sync_playwright

    user = os.environ.get("VERIDICT_SMOKE_USER", "smoke_analyst")
    pw_env = os.environ.get("VERIDICT_SMOKE_PASSWORD", "")
    if not pw_env:
        sys.exit("Set VERIDICT_SMOKE_PASSWORD (dev credential, never committed).")

    with sync_playwright() as p:
        browser = _launch(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(CONSOLE_INIT)
        page = ctx.new_page()

        # --- live login ---
        page.goto(LIVE, wait_until="networkidle")
        page.locator('input[autocomplete="username"]').fill(user)
        page.locator('input[type="password"]').fill(pw_env)
        page.get_by_role("button", name="Sign In").click()
        page.locator("aside").wait_for(state="visible", timeout=15000)
        page.wait_for_timeout(800)

        for dark, tag in ((True, "dark"), (False, "light")):
            _theme(page, dark)
            _snap(page, f"{tag}-workbench")

            # detail view
            try:
                page.wait_for_selector("table tbody tr", timeout=25000)
            except Exception:
                pass
            row = page.locator("table tbody tr").first
            if row.count():
                row.click()
                page.wait_for_timeout(700)
                _snap(page, f"{tag}-detail")
                page.get_by_role("button", name="Back").first.click()
                page.wait_for_timeout(400)

            # system view (mid-verify: trigger audit verify then shoot)
            page.get_by_role("button", name="System & Audit").click()
            page.wait_for_timeout(500)
            _snap(page, f"{tag}-system")
            page.get_by_role("button", name="Investigations").click()
            page.wait_for_timeout(300)

        # approver + modal frame: login as approver in a second context
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx2.add_init_script(CONSOLE_INIT)
        p2 = ctx2.new_page()
        p2.goto(LIVE, wait_until="networkidle")
        p2.locator('input[autocomplete="username"]').fill(
            os.environ.get("VERIDICT_SMOKE_APPROVER", "smoke_appr"))
        p2.locator('input[type="password"]').fill(pw_env)
        p2.get_by_role("button", name="Sign In").click()
        p2.locator("aside").wait_for(state="visible", timeout=15000)
        p2.wait_for_timeout(600)
        try:
            p2.wait_for_selector("table tbody tr", timeout=25000)
        except Exception:
            pass
        row = p2.locator("table tbody tr").first
        if row.count():
            row.click()
            p2.wait_for_timeout(700)
            appr_reason = p2.locator("input[placeholder*='rationale' i]")
            if appr_reason.count():
                appr_reason.fill("capture-frame rationale")
            p2.wait_for_timeout(300)
            _snap(p2, "dark-approver-modal")
        ctx2.close()

        # console transcript (live session)
        con = page.evaluate("window.__con || []")
        (OUT / "console.json").write_text(json.dumps(con, indent=2))
        print(f"console.json: {len(con)} entries")

        # --- demo mode: seeded panel + zero-socket proof ---
        dctx = browser.new_context(viewport={"width": 1440, "height": 900})
        dctx.add_init_script(CONSOLE_INIT)
        dp = dctx.new_page()
        dp.goto(DEMO, wait_until="networkidle")
        dp.locator('input[autocomplete="username"]').fill("demo")
        dp.locator('input[type="password"]').fill("demo")
        dp.get_by_role("button", name="Sign In").click()
        dp.locator("aside").wait_for(state="visible", timeout=15000)
        dp.wait_for_timeout(600)
        bell = dp.get_by_role("button", name="Notifications")
        bell.click()
        dp.wait_for_timeout(800)
        _snap(dp, "dark-demo-panel")
        sockets = dp.evaluate(
            "performance.getEntriesByType('resource').map(e=>e.name)"
            ".filter(u=>u.includes('/api/events')||u.includes('events/stream'))")
        (OUT / "demo_sockets.json").write_text(json.dumps({
            "api_events_requests": len([u for u in sockets if '/api/events' in u]),
            "stream_requests": len([u for u in sockets if 'events/stream' in u]),
            "matched": sockets,
        }, indent=2))
        print(f"demo_sockets.json: {len(sockets)} socket requests")
        dctx.close()
        ctx.close()
        browser.close()

    print(f"frames -> {OUT}")


if __name__ == "__main__":
    main()
