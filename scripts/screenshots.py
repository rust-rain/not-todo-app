"""Regenerate the README screenshots in docs/images/ from the demo data.

    uv run --with playwright python scripts/screenshots.py
    (first time: uv run --with playwright playwright install chromium)

Seeds a throwaway database, starts the server on a spare port, and drives headless Chromium
through the views using the UI's deep links (#board/3, #explore?view=…).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
VIEWPORT = {"width": 1440, "height": 900}
SCALE = 1.5


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"server did not start: {url}")


def find_task_id(base: str, title_start: str) -> int:
    import json

    tasks = json.load(urllib.request.urlopen(f"{base}/api/tasks?include_closed=true"))
    return next(t["id"] for t in tasks if t["title"].startswith(title_start))


def shoot(
    page: Page, base: str, hash_: str, name: str, ready: str = ".card", settle: float = 0.6, full_page: bool = False
) -> None:
    page.goto(f"{base}/#{hash_}")
    page.wait_for_selector(ready, timeout=15000)
    time.sleep(settle)
    path = OUT / f"{name}.png"
    page.screenshot(path=str(path), full_page=full_page)
    print("wrote", path.relative_to(ROOT))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "NOTTODO_DB": str(Path(tmp) / "demo.db"), "NOTTODO_API_TOKEN": ""}
        env.pop("NOTTODO_URL", None)
        nottodo = [sys.executable, "-m", "nottodo.cli"]
        subprocess.run([*nottodo, "seed-demo"], env=env, check=True, capture_output=True)
        server = subprocess.Popen(
            [*nottodo, "serve", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            wait_for(f"{base}/api/health")
            drawer_id = find_task_id(base, "Review Marco")
            with sync_playwright() as p:
                browser = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
                for scheme in ("light", "dark"):
                    ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=SCALE, color_scheme=scheme)
                    page = ctx.new_page()
                    if scheme == "dark":
                        shoot(page, base, "board", "board-dark")
                        ctx.close()
                        continue
                    shoot(page, base, "next", "next-up")
                    shoot(page, base, "board", "board")
                    shoot(page, base, "matrix", "matrix")
                    shoot(page, base, "upcoming", "upcoming")
                    shoot(page, base, "dropped", "not-to-do")
                    shoot(page, base, f"board/{drawer_id}", "task-drawer", ready="#drawer.open .history", settle=1.0)
                    shoot(
                        page,
                        base,
                        "explore?view=Projects by urgency",
                        "explore-2d",
                        ready="#plot .main-svg",
                        settle=1.5,
                        full_page=True,
                    )
                    shoot(
                        page,
                        base,
                        "explore?view=3D: importance × urgency × effort",
                        "explore-3d",
                        ready="#plot .main-svg",
                        settle=3.0,
                        full_page=True,
                    )
                    shoot(page, base, "insights", "insights", ready=".findings", settle=1.5)
                    # GitHub social preview: 1280×640
                    ctx.close()
                    ctx = browser.new_context(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
                    shoot(ctx.new_page(), base, "next", "social-preview")
                    ctx.close()
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
