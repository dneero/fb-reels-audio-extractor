"""Reel and video discovery through a real browser (Playwright).

Supports Facebook Reels, YouTube channels and Instagram profiles. Only public
pages are visited and
only ordinary scrolling is used: the scraper never logs in, imports cookies or
tries to defeat rate limits, CAPTCHAs or other anti-bot protections.
"""

from __future__ import annotations

import asyncio
import random
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from .platforms import (
    canonical_url,
    collection_targets,
    item_key,
    media_id,
    platform_for,
)

EventCB = Callable[[str, str, int], None]


class ScrapeError(RuntimeError):
    """User-facing discovery failure."""


@dataclass
class ScrapeOutcome:
    platform: str
    source_url: str
    profile_name: str = ""
    reels: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


_COLLECT_FB_JS = r"""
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
  const og = document.querySelector('meta[property="og:title"]');
  const h1 = document.querySelector('h1');
  const name = (h1 && h1.innerText.trim()) || (og && og.content) || '';
  return {
    tiles,
    htmlIds: ids.slice(0, 600),
    profileName: name.replace(/\s*\|\s*Facebook\s*$/i, '').trim(),
    gate: /see more on facebook|log in to see|log in to continue/i.test(body)
  };
}
"""

_COLLECT_YT_JS = r"""
() => {
  const tiles = [];
  const seen = new Set();
  const clean = (node) => ((node && (node.getAttribute('title') || node.textContent)) || '')
    .trim().replace(/\s+/g, ' ');
  document.querySelectorAll('a[href*="/watch"], a[href*="/shorts/"]').forEach((a) => {
    const href = a.href || "";
    if (!/youtube\.com/i.test(href)) return;
    const m = href.match(/[?&]v=([A-Za-z0-9_-]{6,20})/)
           || href.match(/\/shorts\/([A-Za-z0-9_-]{6,20})/);
    if (!m) return;
    const id = m[1];
    if (seen.has(id)) return;
    const holder = a.closest('ytd-rich-item-renderer, ytd-video-renderer, ytd-grid-video-renderer, ytd-reel-item-renderer, ytd-rich-grid-media, ytd-compact-video-renderer')
      || a.parentElement || a;
    const titleNode = holder.querySelector('#video-title-link, a#video-title, #video-title, h3 a');
    const anchorTitle = Array.from(holder.querySelectorAll('a[href*="/watch"], a[href*="/shorts/"]'))
      .map((n) => (n.innerText || '').trim().replace(/\s+/g, ' '))
      .filter((t) => t.length > 3)
      .sort((x, y) => y.length - x.length)[0] || '';
    const title = anchorTitle || clean(titleNode) || (a.getAttribute('title') || '').trim();
    const metaNode = holder.querySelector('#metadata-line');
    const ariaMeta = Array.from(holder.querySelectorAll('[aria-label*="view"], [aria-label*="View"]'))
      .map((n) => n.getAttribute('aria-label'))
      .filter(Boolean)
      .join(' ');
    const meta = (ariaMeta || ((metaNode && metaNode.innerText) || '')
      || ((holder.innerText || '').replace(/\s+/g, ' '))).replace(/\s+/g, ' ').trim().slice(0, 200);
    seen.add(id);
    tiles.push({
      id,
      href,
      title: title.slice(0, 300),
      meta: meta.slice(0, 200),
      label: (a.getAttribute('aria-label') || '').trim().slice(0, 300),
      text: ((a.innerText || '').trim().replace(/\s+/g, ' ')).slice(0, 220)
    });
  });
  const body = (document.body && document.body.innerText) || '';
  const og = document.querySelector('meta[property="og:title"]');
  const name = ((og && og.content) || document.title || '')
    .replace(/\s*-\s*YouTube\s*$/i, '').trim();
  return {
    tiles,
    profileName: name,
    gate: /sign in to confirm you.?re not a bot|this channel does not exist|this page isn.?t available/i.test(body),
    empty: /this channel has no videos|no videos yet/i.test(body)
  };
}
"""

_COLLECT_IG_JS = r"""
() => {
  const tiles = [];
  const seen = new Set();
  document.querySelectorAll('a[href]').forEach((a) => {
    const href = a.href || "";
    if (!/instagram\.com/i.test(href)) return;
    const m = href.match(/\/(?:reels?|p|tv)\/([A-Za-z0-9_-]{5,})/);
    if (!m) return;
    const id = m[1];
    if (seen.has(id)) return;
    seen.add(id);
    const img = a.querySelector('img');
    tiles.push({
      href,
      id,
      label: (a.getAttribute('aria-label') || '').trim().slice(0, 200),
      text: (a.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 200),
      alt: ((img && img.getAttribute('alt')) || '').trim().replace(/\s+/g, ' ').slice(0, 200)
    });
  });
  const body = (document.body && document.body.innerText) || '';
  const og = document.querySelector('meta[property="og:title"]');
  const rawName = ((og && og.content) || document.title || '').trim();
  const name = rawName
    .replace(/\s*\(@[^)]*\).*$/i, '')
    .replace(/\s*[•|]\s*Instagram.*$/i, '')
    .trim();
  const h1 = document.querySelector('h1');
  return {
    tiles,
    profileName: name || ((h1 && h1.innerText.trim()) || ''),
    gate: /log in to continue|you must log in|log in to see photos and videos|sign up to see|sorry, this page isn.?t available/i.test(body)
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

_FB_LOGIN_JS = r"""
() => {
  const body = (document.body && document.body.innerText) || "";
  return {
    hasEmailField: !!document.querySelector('input[name="email"], input[name="pass"]'),
    mentionsLogin: /log in to facebook|log into facebook|you must log in|see more on facebook/i.test(body)
  };
}
"""

_VIEW_RE = re.compile(
    r"([\d][\d.,]*)\s*(thousand|million|billion|[KMB])?\s*(?=views?\b)", re.IGNORECASE
)
_MULTIPLIERS = {
    "K": 1_000,
    "THOUSAND": 1_000,
    "M": 1_000_000,
    "MILLION": 1_000_000,
    "B": 1_000_000_000,
    "BILLION": 1_000_000_000,
}
_VIEW_CLAUSE_RE = re.compile(r"\s+\d[\d.,]*\s*[KMB]?\s+views?\b.*$", re.IGNORECASE)
_PLAIN_VIEW_RE = re.compile(r"^([\d][\d.,]*)\s*([KMB])?$", re.IGNORECASE)
_DURATION_RE = re.compile(r"\s+\d{1,2}:\d{2}(?::\d{2})?$")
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
    "shorts",
}


def _parse_views(*values: str) -> int:
    """Turn a Facebook/YouTube view label ("168K", "1.2M views") into an int."""
    for value in values:
        text = (value or "").strip()
        if not text:
            continue
        match = _VIEW_RE.search(text)
        if not match:
            match = _PLAIN_VIEW_RE.match(text.replace("views", "").replace("view", "").strip())
        if not match:
            continue
        try:
            number = float(match.group(1).replace(",", "").rstrip("."))
        except ValueError:
            continue
        multiplier = _MULTIPLIERS.get((match.group(2) or "").upper(), 1)
        return int(number * multiplier)
    return 0


def _clean_caption(*candidates: str) -> str:
    """Pick a real title, ignoring tile labels, view counters and durations."""
    for value in candidates:
        text = " ".join((value or "").split())
        if len(text) < 3:
            continue
        text = _DURATION_RE.sub("", text).strip()
        text = _VIEW_CLAUSE_RE.sub("", text).strip()
        lowered = text.lower().strip(" .:-")
        if not text or lowered in _GENERIC_LABELS:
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
        "Reject all",
        "Only allow essential cookies",
        "Decline optional cookies",
        "I agree",
        "Got it",
        "Not now",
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


async def _launch_browser(pw: Any, headless: bool, error_type: type[Exception]) -> Any:
    """Playwright's Chromium, or the Edge/Chrome already installed on the machine.

    The portable build leaves Playwright's Chromium out to stay small; those browsers speak
    the same protocol, so discovery still works without a second browser download.
    """
    try:
        return await pw.chromium.launch(headless=headless)
    except error_type as exc:
        if "Executable doesn't exist" not in str(exc):
            raise ScrapeError(
                "The browser could not start. Run install.bat or use "
                "Settings → Install Playwright browser."
            ) from exc
        last: BaseException = exc
        for channel in ("msedge", "chrome"):
            try:
                return await pw.chromium.launch(headless=headless, channel=channel)
            except error_type as channel_exc:
                last = channel_exc
        raise ScrapeError(
            "Chromium is not installed for Playwright and no Microsoft Edge or Google Chrome "
            "was found. Run install.bat or use Settings → Install Playwright browser."
        ) from last


async def _discover_async(
    platform_key: str,
    source_url: str,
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
        raise ScrapeError("Playwright is not installed. Run install.bat, then try again.") from exc

    platform = platform_for(platform_key)
    targets = collection_targets(platform.key, source_url)
    outcome = ScrapeOutcome(platform=platform.key, source_url=source_url)
    found: dict[str, dict[str, Any]] = {}
    seen_keys: set[str] = set()
    gate_seen = False
    empty_targets: list[str] = []

    def emit(message: str, stage: str = "scan") -> None:
        on_event(stage, message, len(found))

    def absorb(payload: dict) -> int:
        nonlocal gate_seen
        gate_seen = gate_seen or bool(payload.get("gate"))
        if payload.get("profileName") and not outcome.profile_name:
            outcome.profile_name = payload["profileName"]
        added = 0
        for tile in payload.get("tiles") or []:
            item_id = str(tile.get("id") or "")
            if not item_id:
                continue
            key = item_key(platform.key, item_id)
            caption = _clean_caption(
                tile.get("title", ""),
                tile.get("meta", ""),
                tile.get("label", ""),
                tile.get("text", "") or tile.get("alt", ""),
            )
            views = _parse_views(
                tile.get("meta", ""), tile.get("label", ""), tile.get("text", ""), tile.get("title", "")
            )
            existing = found.get(key)
            if existing is not None:
                # Tiles render progressively: keep the first link but fill in missing details.
                if caption and not existing["caption"]:
                    existing["caption"] = caption
                if views and not existing["views"]:
                    existing["views"] = views
                continue
            seen_keys.add(key)
            found[key] = {
                "platform": platform.key,
                "reel_id": item_id,
                "url": canonical_url(platform.key, item_id),
                "author": outcome.profile_name.strip(),
                "caption": caption,
                "views": views,
                "order": len(found) + 1,
            }
            added += 1
        for item_id in payload.get("htmlIds") or []:
            item_id = str(item_id)
            key = item_key(platform.key, item_id)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            found[key] = {
                "platform": platform.key,
                "reel_id": item_id,
                "url": canonical_url(platform.key, item_id),
                "author": outcome.profile_name.strip(),
                "caption": "",
                "views": 0,
                "order": len(found) + 1,
            }
            added += 1
        return added

    emit(f"Opening {targets[0]}")

    try:
        async with async_playwright() as pw:
            browser = await _launch_browser(pw, headless, PWError)
            try:
                context = await browser.new_context(
                    viewport={"width": 1440, "height": 950},
                    locale="en-US",
                )
                page = await context.new_page()
                page.set_default_timeout(45_000)
                viewport = page.viewport_size or {"width": 1440, "height": 950}
                total_before = 0

                for target in targets:
                    emit(f"Opening {target}")
                    try:
                        await page.goto(target, wait_until="domcontentloaded", timeout=60_000)
                    except PWError as exc:
                        if "has been closed" in str(exc):
                            raise ScrapeError(
                                "The browser window was closed before the scan finished. Keep it open "
                                "while the scanner scrolls, then try again."
                            ) from exc
                        raise ScrapeError(f"Could not open {target}: {exc}") from exc

                    try:
                        await page.wait_for_load_state("networkidle", timeout=12_000)
                    except PWError:
                        pass
                    await page.wait_for_timeout(1500)
                    await _dismiss_dialogs(page)

                    page_before = len(found)
                    for _ in range(8):
                        payload = await _safe_evaluate(page, _COLLECT_JS[platform.key], PWError)
                        if payload:
                            absorb(payload)
                        if len(found) > page_before:
                            break
                        await page.wait_for_timeout(1500)

                    if len(found) == page_before:
                        empty_targets.append(target)
                        if platform.key == "facebook":
                            state = await page.evaluate(_FB_LOGIN_JS)
                            if "/login" in page.url or state.get("hasEmailField") or state.get("mentionsLogin"):
                                raise ScrapeError(
                                    "Facebook shows its login gate for this page, so its Reels are not "
                                    "available to a signed-out visitor. This app does not sign in or bypass "
                                    "that gate. Another public page may work."
                                )
                            raise ScrapeError(
                                "No public Reels were found on this page. The page may have no Reels, or "
                                "Facebook served a limited page. Try again later with the browser visible."
                            )
                        if platform.key == "instagram":
                            if "/accounts/login" in page.url or gate_seen:
                                raise ScrapeError(
                                    "Instagram shows its login gate for this profile, so its Reels are "
                                    "not available to a signed-out visitor. This app does not sign in "
                                    "or bypass that gate. Another public profile may work."
                                )
                            raise ScrapeError(
                                "No public Reels were found on this profile. It may have no Reels, or "
                                "Instagram served a limited page. Try again later with the browser visible."
                            )
                        # YouTube: a channel may simply have no Shorts.
                        continue

                    emit(f"Found {len(found)} items - scrolling")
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
                        payload = await _safe_evaluate(page, _COLLECT_JS[platform.key], PWError)
                        if payload:
                            absorb(payload)

                        stale_rounds = stale_rounds + 1 if len(found) == before else 0
                        emit(f"Scroll {index}/{max_scrolls} - {len(found)} items found")

                        if stale_rounds >= 4 and index >= 3:
                            outcome.notes.append(
                                f"Stopped scrolling {target.rsplit('/', 1)[-1]} after four rounds "
                                "without new items."
                            )
                            break
                        if (
                            index >= 3
                            and len(found) == before
                            and not scroll_state.get("docScrollable")
                            and not scroll_state.get("innerScrollable")
                        ):
                            outcome.notes.append("The page cannot scroll further, so the grid is complete.")
                            break

                    # Final pass: tiles render progressively, so refresh captions and view counts.
                    payload = await _safe_evaluate(page, _COLLECT_JS[platform.key], PWError)
                    if payload:
                        absorb(payload)
                    total_before = len(found)
                if total_before == 0 and not found:
                    if platform.key == "youtube":
                        raise ScrapeError(
                            "No public videos were found on this channel. It may have no Videos or Shorts, "
                            "or YouTube served a limited page."
                        )
                    if platform.key == "instagram":
                        raise ScrapeError(
                            "No public Reels were found on this profile. It may have no Reels, or "
                            "Instagram served a limited page."
                        )
            finally:
                try:
                    await browser.close()
                except Exception:
                    pass
    except ScrapeError:
        raise
    except PWError as exc:  # pragma: no cover - unexpected browser error
        if "has been closed" in str(exc):
            raise ScrapeError(
                "The browser window was closed before the scan finished. Keep it open while the "
                "scanner scrolls, then try again."
            ) from exc
        raise ScrapeError(f"Browser error while scanning: {exc}") from exc
    except ValueError as exc:
        raise ScrapeError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise ScrapeError(f"Scanning failed: {exc}") from exc

    if headless and platform.key == "facebook" and len(found) < 15:
        outcome.notes.append(
            "Headless browser: Facebook serves only a partial grid. Run the scan with the browser "
            "window visible (Settings → uncheck headless) for complete results."
        )
    if gate_seen:
        if platform.key == "facebook":
            outcome.notes.append(
                "Facebook also showed its 'See more on Facebook' login prompt; additional Reels may "
                "sit behind the login gate."
            )
        elif platform.key == "instagram":
            outcome.notes.append(
                "Instagram also showed a login prompt; additional Reels may sit behind the login gate."
            )
        else:
            outcome.notes.append("YouTube showed a sign-in or availability notice during the scan.")
    if empty_targets and len(found):
        outcome.notes.append(
            "Some tabs had no items: " + ", ".join(target.rsplit("/", 1)[-1] for target in empty_targets)
        )

    outcome.reels = sorted(found.values(), key=lambda item: item["order"])
    emit(f"Scan finished - {len(outcome.reels)} unique items", "done")
    return outcome


_COLLECT_JS = {
    "facebook": _COLLECT_FB_JS,
    "youtube": _COLLECT_YT_JS,
    "instagram": _COLLECT_IG_JS,
}


async def _safe_evaluate(page, script: str, error_type) -> dict:
    """Evaluate a collector script, returning {} if the page went away mid-scan."""
    try:
        return await page.evaluate(script) or {}
    except error_type:
        return {}


def discover(
    platform_key: str,
    source_url: str,
    *,
    headless: bool = False,
    max_scrolls: int = 30,
    scroll_delay: float = 2.0,
    on_event: EventCB | None = None,
) -> ScrapeOutcome:
    """Discover media items on a public profile, page or channel (Facebook, YouTube, Instagram)."""
    events = on_event or (lambda stage, message, count: None)
    return _run_coroutine(
        _discover_async(
            platform_key,
            source_url,
            headless=headless,
            max_scrolls=max_scrolls,
            scroll_delay=scroll_delay,
            on_event=events,
        )
    )
