"""Reel discovery through a real browser (Playwright).

Only public pages are visited and only ordinary scrolling is used. The scraper
never attempts to log in, solve challenges or work around anti-bot protections:
if Facebook asks for a login, the scan stops and says so.

Facebook's logged-out Reels grid renders plain anchors:

    <a aria-label="Reel tile preview" href="/reel/2212297092654258/?s=fb_shorts_profile&stack_idx=0">
        <img alt=""> <span>168K</span>
    </a>

There is no caption in the grid markup, only a view count, so captions are left
empty here and filled from yt-dlp metadata after a Reel is downloaded.
"""

from __future__ import annotations

import asyncio
import random
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from .utils import canonical_reel_url, parse_profile_url, reel_id_from_url, reels_tab_url

EventCB = Callable[[str, str, int], None]


class ScrapeError(RuntimeError):
    """User-facing discovery failure."""


@dataclass
class ScrapeOutcome:
    profile_url: str
    profile_name: str = ""
    reels: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


_COLLECT_JS = r"""
() => {
  const tiles = [];
  document.querySelectorAll('a[href]').forEach((a) => {
    const href = a.href || "";
    if (!/facebook\.com/i.test(href)) return;
    const m = href.match(/\/(?:reel|reels)\/(\d+)/)
           || href.match(/[?&]v=(\d+)/)
           || href.match(/\/videos\/(?:[^/?#]+\/)?(\d+)/);
    if (!m) return;
    const img = a.querySelector('img');
    tiles.push({
      href,
      id: m[1],
      label: (a.getAttribute('aria-label') || '').trim(),
      text: (a.innerText || '').trim().slice(0, 160),
      alt: ((img && img.getAttribute('alt')) || '').trim().slice(0, 200)
    });
  });
  const ids = [];
  const html = document.documentElement.outerHTML || '';
  const re = /\/reels?\/(\d{6,})/g;
  let hit;
  while ((hit = re.exec(html)) !== null) ids.push(hit[1]);
  const body = (document.body && document.body.innerText) || '';
  return {
    tiles,
    htmlIds: ids.slice(0, 600),
    gate: /see more on facebook|log in to see|log in to continue/i.test(body)
  };
}
"""

_SCROLL_JS = r"""
() => {
  window.scrollBy(0, Math.round(window.innerHeight * 0.9));
  let best = null, bestDelta = 0;
  document.querySelectorAll('div').forEach((d) => {
    const delta = d.scrollHeight - d.clientHeight;
    if (delta > bestDelta && d.clientHeight > 250) { bestDelta = delta; best = d; }
  });
  if (best) best.scrollBy(0, Math.round(best.clientHeight * 0.85));
  const de = document.documentElement;
  return {
    scrollY: window.scrollY,
    docScrollable: (de.scrollHeight - de.clientHeight) > 50,
    innerScrollable: bestDelta > 50
  };
}
"""

_LOGIN_JS = r"""
() => {
  const body = (document.body && document.body.innerText) || "";
  return {
    hasEmailField: !!document.querySelector('input[name="email"], input[name="pass"]'),
    mentionsLogin: /log in to facebook|log into facebook|you must log in|see more on facebook/i.test(body),
    bodySnippet: body.slice(0, 600)
  };
}
"""

_VIEW_RE = re.compile(r"^([\d.,]+)\s*([KMB])?$", re.IGNORECASE)
_GENERIC_LABELS = {
    "reel tile preview",
    "reel",
    "reels",
    "reels tab",
    "video",
    "videos",
    "play",
    "watch",
    "see more",
}


def _parse_views(*values: str) -> int:
    """Turn a Facebook view label ("168K", "1.2M") into an integer."""
    for value in values:
        text = (value or "").strip()
        if not text:
            continue
        cleaned = re.sub(r"(?i)\b(views?|plays?)\b", "", text).strip().strip("·").strip()
        match = _VIEW_RE.match(cleaned)
        if not match:
            continue
        try:
            number = float(match.group(1).replace(",", "").rstrip("."))
        except ValueError:
            continue
        multiplier = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get(
            (match.group(2) or "").upper(), 1
        )
        return int(number * multiplier)
    return 0


def _clean_caption(*candidates: str) -> str:
    """Pick a real caption, ignoring tile labels and view counters."""
    for value in candidates:
        text = " ".join((value or "").split())
        if len(text) < 4:
            continue
        lowered = text.lower().strip(" .:")
        if lowered in _GENERIC_LABELS:
            continue
        if re.fullmatch(r"[\d.,\sKkMmBb]+", text):
            continue
        if any(token in lowered for token in ("log in", "sign up", "create new account", "see more")):
            continue
        return text[:300]
    return ""


def _run_coroutine(coro):
    """Run a coroutine from a thread that may or may not already own an event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    box: dict[str, Any] = {}

    def runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001 - re-raised in caller thread
            box["error"] = exc

    thread = threading.Thread(target=runner, name="scrape-loop", daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


async def _dismiss_dialogs(page) -> None:
    from playwright.async_api import Error as PWError

    for name in (
        "Allow all cookies",
        "Accept all",
        "Only allow essential cookies",
        "Decline optional cookies",
        "Close",
    ):
        try:
            button = page.get_by_role("button", name=name, exact=False)
            if await button.count() > 0:
                await button.first.click(timeout=1500)
                await page.wait_for_timeout(500)
        except PWError:
            continue
        except Exception:
            continue


async def _scrape_async(
    profile_url: str,
    *,
    headless: bool,
    max_scrolls: int,
    scroll_delay: float,
    on_event: EventCB,
) -> ScrapeOutcome:
    try:
        from playwright.async_api import Error as PWError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise ScrapeError(
            "Playwright is not installed. Run install.bat, then try again."
        ) from exc

    clean_url, _slug = parse_profile_url(profile_url)
    reels_url = reels_tab_url(clean_url)
    outcome = ScrapeOutcome(profile_url=clean_url)
    found: dict[str, dict[str, Any]] = {}
    gate_seen = False

    def emit(message: str, stage: str = "scan") -> None:
        on_event(stage, message, len(found))

    def absorb(payload: dict) -> int:
        nonlocal gate_seen
        gate_seen = gate_seen or bool(payload.get("gate"))
        added = 0
        for tile in payload.get("tiles") or []:
            reel_id = str(tile.get("id") or "")
            if not reel_id or reel_id in found:
                continue
            found[reel_id] = {
                "reel_id": reel_id,
                "url": canonical_reel_url(reel_id),
                "author": outcome.profile_name.strip(),
                "caption": _clean_caption(tile.get("text", ""), tile.get("label", ""), tile.get("alt", "")),
                "views": _parse_views(tile.get("text", ""), tile.get("label", "")),
                "order": len(found) + 1,
            }
            added += 1
        for reel_id in payload.get("htmlIds") or []:
            reel_id = str(reel_id)
            if not reel_id or reel_id in found:
                continue
            found[reel_id] = {
                "reel_id": reel_id,
                "url": canonical_reel_url(reel_id),
                "author": outcome.profile_name.strip(),
                "caption": "",
                "views": 0,
                "order": len(found) + 1,
            }
            added += 1
        return added

    emit(f"Opening {reels_url}")

    try:
        async with async_playwright() as pw:
            try:
                browser = await pw.chromium.launch(headless=headless)
            except PWError as exc:
                raise ScrapeError(
                    "Chromium is not installed for Playwright. Run install.bat or use "
                    "Settings → Install Playwright browser."
                ) from exc
            try:
                context = await browser.new_context(
                    viewport={"width": 1440, "height": 950},
                    locale="en-US",
                )
                page = await context.new_page()
                page.set_default_timeout(45_000)
                try:
                    await page.goto(reels_url, wait_until="domcontentloaded", timeout=60_000)
                except PWError as exc:
                    raise ScrapeError(f"Could not open the page: {exc}") from exc

                try:
                    await page.wait_for_load_state("networkidle", timeout=12_000)
                except PWError:
                    pass
                await page.wait_for_timeout(1500)
                await _dismiss_dialogs(page)

                try:
                    outcome.profile_name = (
                        await page.evaluate(
                            """() => {
                                const h1 = document.querySelector('h1');
                                const meta = document.querySelector('meta[property="og:title"]');
                                const name = (h1 && h1.innerText.trim()) || (meta && meta.content) || "";
                                return name.replace(/\\s*\\|\\s*Facebook\\s*$/i, "").trim();
                            }"""
                        )
                        or ""
                    )
                except Exception:
                    outcome.profile_name = ""

                # Tiles render progressively; poll before declaring the page empty.
                for _ in range(8):
                    try:
                        absorb(await page.evaluate(_COLLECT_JS))
                    except PWError:
                        pass
                    if found:
                        break
                    await page.wait_for_timeout(1500)

                if not found:
                    state = await page.evaluate(_LOGIN_JS)
                    if "/login" in page.url or state.get("hasEmailField") or state.get("mentionsLogin"):
                        raise ScrapeError(
                            "Facebook shows its login gate for this page, so its Reels are not available to a "
                            "signed-out visitor. This app does not sign in or bypass that gate. Another public "
                            "page may work; open this one manually in a browser to check what a visitor sees."
                        )
                    raise ScrapeError(
                        "No public Reels were found on this page. The page may have no Reels, or Facebook "
                        "may have served a limited page. Try again later with the browser window visible."
                    )

                emit(f"Found {len(found)} Reels - scrolling", "scan")
                viewport = page.viewport_size or {"width": 1440, "height": 950}
                stale_rounds = 0
                for index in range(1, max(1, int(max_scrolls)) + 1):
                    before = len(found)
                    scroll_state: dict[str, Any] = {}
                    try:
                        await page.mouse.move(viewport["width"] // 2, viewport["height"] // 2)
                        await page.mouse.wheel(0, 1200)
                        scroll_state = await page.evaluate(_SCROLL_JS)
                    except PWError:
                        pass
                    await page.wait_for_timeout(int(scroll_delay * 1000) + random.randint(150, 900))
                    try:
                        absorb(await page.evaluate(_COLLECT_JS))
                    except PWError:
                        pass

                    stale_rounds = stale_rounds + 1 if len(found) == before else 0
                    emit(f"Scroll {index}/{max_scrolls} - {len(found)} Reels found")

                    if stale_rounds >= 4 and index >= 3:
                        outcome.notes.append("Stopped scrolling after four rounds without new Reels.")
                        break
                    if (
                        index >= 3
                        and len(found) == before
                        and not scroll_state.get("docScrollable")
                        and not scroll_state.get("innerScrollable")
                    ):
                        outcome.notes.append("The page cannot scroll further, so the grid is complete.")
                        break

                try:
                    absorb(await page.evaluate(_COLLECT_JS))
                except PWError:
                    pass
            finally:
                try:
                    await browser.close()
                except Exception:
                    pass
    except ScrapeError:
        raise
    except PWError as exc:  # pragma: no cover - unexpected browser error
        raise ScrapeError(f"Browser error while scanning: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ScrapeError(f"Scanning failed: {exc}") from exc

    if headless and len(found) < 15:
        outcome.notes.append(
            "Headless browser: Facebook served only a partial grid. Run the scan with the browser "
            "window visible (Settings → uncheck headless) for complete results."
        )
    if gate_seen:
        outcome.notes.append(
            "Facebook also showed its 'See more on Facebook' login prompt; additional Reels may sit "
            "behind the login gate."
        )

    outcome.reels = sorted(found.values(), key=lambda item: item["order"])
    emit(f"Scan finished - {len(outcome.reels)} unique Reels", "done")
    return outcome


def scrape_profile(
    profile_url: str,
    *,
    headless: bool = False,
    max_scrolls: int = 30,
    scroll_delay: float = 2.0,
    on_event: EventCB | None = None,
) -> ScrapeOutcome:
    """Discover Reel URLs on a public profile or page."""
    events = on_event or (lambda stage, message, count: None)
    return _run_coroutine(
        _scrape_async(
            profile_url,
            headless=headless,
            max_scrolls=max_scrolls,
            scroll_delay=scroll_delay,
            on_event=events,
        )
    )
