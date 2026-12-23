"""Reproducible hero-GIF generator for the VERIDICT dashboard.

Builds the frontend in demo mode, serves `vite preview`, drives a real
system browser (Edge, falling back to Chrome — never downloads a binary)
via Playwright, captures four deterministic shots, and encodes an
optimized looping GIF into assets/hero.gif (<2 MB).

Usage: uv run python scripts/make_hero_gif.py
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND = REPO_ROOT / "frontend"
ASSETS = REPO_ROOT / "assets"
GIF_PATH = ASSETS / "hero.gif"
PREVIEW_PORT = 4173
BASE_URL = f"http://127.0.0.1:{PREVIEW_PORT}"
MAX_GIF_BYTES = 2 * 1024 * 1024
FRAME_MS = 1500


NPM = shutil.which("npm") or shutil.which("npm.cmd") or "npm"


def _run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"$ {' '.join(cmd)}  (cwd={cwd})")
    subprocess.run(cmd, cwd=cwd, env=env, check=True, shell=os.name == "nt")


def _wait_for_server(timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/", timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError(f"vite preview did not come up on {BASE_URL}")


def _launch_browser(pw):
    for channel in ("msedge", "chrome"):
        try:
            browser = pw.chromium.launch(channel=channel)
            print(f"Launched system browser: {channel}")
            return browser
        except Exception as exc:  # noqa: BLE001 - try next channel
            print(f"channel={channel} unavailable: {exc}")
    print(
        "STOP: neither msedge nor chrome channel is available. "
        "Install a system browser; this script never downloads binaries."
    )
    sys.exit(2)


def _capture_shots(page) -> list[Image.Image]:
    shots: list[Image.Image] = []

    def snap(name: str) -> None:
        buf = page.screenshot(type="png")
        shots.append(Image.open(io.BytesIO(buf)).convert("RGB"))
        print(f"captured: {name}")

    # (a) Investigations list with a row hovered (dark theme).
    page.goto(BASE_URL, wait_until="networkidle")
    page.locator('input[autocomplete="username"]').fill("demo")
    page.locator('input[type="password"]').fill("demo-pass-123")
    page.get_by_role("button", name="Sign In").click()
    row = page.locator("table tbody tr").first
    row.wait_for(state="visible")
    row.hover()
    page.wait_for_timeout(400)
    snap("investigations-list-hover")

    # (b) Investigation detail showing cited evidence.
    row.click()
    page.get_by_text("Cited Evidence").wait_for(state="visible")
    page.wait_for_timeout(300)
    snap("investigation-detail")

    # (c) Light theme after toggling (header's first icon button).
    page.locator("header button").first.click()
    page.locator("html:not(.dark)").wait_for(state="attached")
    page.wait_for_timeout(400)
    snap("light-theme-detail")

    # (d) System & Audit view with VERIFIED badge.
    page.get_by_role("button", name="System & Audit").click()
    page.get_by_text("VERIFIED", exact=False).first.wait_for(state="visible")
    page.wait_for_timeout(300)
    snap("system-audit-verified")

    return shots


def _encode_gif(frames: list[Image.Image]) -> bytes:
    """Encode frames to an optimized looping GIF under MAX_GIF_BYTES."""
    for colors in (256, 128, 64):
        for scale in (1.0, 0.85, 0.7):
            sized = [
                f.resize(
                    (int(f.width * scale), int(f.height * scale)),
                    Image.LANCZOS,
                )
                if scale != 1.0
                else f
                for f in frames
            ]
            quantized = [f.quantize(colors=colors, method=Image.MEDIANCUT) for f in sized]
            buf = io.BytesIO()
            quantized[0].save(
                buf,
                format="GIF",
                save_all=True,
                append_images=quantized[1:],
                duration=FRAME_MS,
                loop=0,
                optimize=True,
                disposal=2,
            )
            data = buf.getvalue()
            print(
                f"palette={colors} scale={scale}: {len(data) / 1024:.0f} KiB"
            )
            if len(data) <= MAX_GIF_BYTES:
                return data
    raise RuntimeError("Could not encode GIF under 2 MB even at minimal settings")


def main() -> int:
    ASSETS.mkdir(exist_ok=True)

    env = {**os.environ, "VITE_DEMO_MODE": "true"}
    _run([NPM, "run", "build"], cwd=FRONTEND, env=env)

    preview = subprocess.Popen(
        [NPM, "run", "preview", "--", "--port", str(PREVIEW_PORT), "--host", "127.0.0.1"],
        cwd=FRONTEND,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=os.name == "nt",
    )
    try:
        _wait_for_server()
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = _launch_browser(pw)
            try:
                context = browser.new_context(
                    viewport={"width": 1280, "height": 720},
                    color_scheme="dark",
                )
                page = context.new_page()
                frames = _capture_shots(page)
                context.close()
            finally:
                browser.close()
    finally:
        preview.terminate()
        try:
            preview.wait(timeout=10)
        except subprocess.TimeoutExpired:
            preview.kill()

    data = _encode_gif(frames)
    GIF_PATH.write_bytes(data)
    print(f"Wrote {GIF_PATH} ({len(data) / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
