"""Supported platforms, URL parsing and media item construction.

Facebook Reels, YouTube videos and Instagram posts are all handled here so the
scraper, the queue and the UI stay platform-agnostic. A "media item" is a dict
with the keys
``platform``, ``reel_id`` (the platform media id), ``url``, ``author``,
``caption``, ``views`` and ``order``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

MODE_SINGLE = "single"
MODE_COLLECTION = "collection"


@dataclass(frozen=True)
class Platform:
    key: str
    label: str
    hosts: tuple[str, ...]
    single_placeholder: str
    collection_placeholder: str
    single_help: str
    collection_help: str
    collection_noun: str


FACEBOOK = Platform(
    key="facebook",
    label="Facebook",
    hosts=("facebook.com", "fb.com"),
    single_placeholder="https://www.facebook.com/reel/1234567890",
    collection_placeholder="https://www.facebook.com/page.name",
    single_help="Paste a public Reel or video URL. It is added straight to the preview.",
    collection_help="Paste a public profile or page URL. Its Reels tab is scanned.",
    collection_noun="page",
)

YOUTUBE = Platform(
    key="youtube",
    label="YouTube",
    hosts=("youtube.com", "youtu.be"),
    single_placeholder="https://www.youtube.com/watch?v=VIDEO_ID or https://youtu.be/VIDEO_ID",
    collection_placeholder="https://www.youtube.com/@channel",
    single_help="Paste a public video or Shorts URL. It is added straight to the preview.",
    collection_help="Paste a channel URL. Its Videos and Shorts tabs are scanned.",
    collection_noun="channel",
)

INSTAGRAM = Platform(
    key="instagram",
    label="Instagram",
    hosts=("instagram.com", "instagr.am"),
    single_placeholder="https://www.instagram.com/reel/ABC123xyz/",
    collection_placeholder="https://www.instagram.com/username",
    single_help="Paste a public Reel, video or post URL. It is added straight to the preview.",
    collection_help="Paste a public profile URL. Its Reels tab is scanned.",
    collection_noun="profile",
)

PLATFORMS: dict[str, Platform] = {
    FACEBOOK.key: FACEBOOK,
    YOUTUBE.key: YOUTUBE,
    INSTAGRAM.key: INSTAGRAM,
}
PLATFORM_KEYS = tuple(PLATFORMS)
PLATFORM_LABELS = tuple(platform.label for platform in PLATFORMS.values())

_FB_ID_PATTERNS = (
    re.compile(r"/reels?/(\d+)"),
    re.compile(r"[?&]v=(\d+)"),
    re.compile(r"/videos/(?:[^/?#]+/)?(\d+)"),
)
_FB_SINGLE_PATHS = {"reel", "reels", "watch", "video", "videos", "stories", "story"}
_FB_BLOCKED_PATHS = {"login", "checkpoint", "privacy", "policies", "help", "settings", "home.php"}
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_YT_CHANNEL_PREFIXES = ("@", "c", "user", "channel")
_YT_NON_CHANNEL = {"watch", "shorts", "playlist", "results", "feed", "hashtag", "live", "embed", "v"}
_IG_ID_PATTERN = re.compile(r"/(?:reels?|p|tv)/([A-Za-z0-9_-]{5,30})")
_IG_SINGLE_PATHS = {"reel", "reels", "p", "tv"}
_IG_BLOCKED_PATHS = {
    "accounts",
    "about",
    "api",
    "challenge",
    "developer",
    "direct",
    "emails",
    "explore",
    "graphql",
    "legal",
    "oauth",
    "privacy",
    "session",
    "stories",
    "web",
}


def platform_for(platform_key: str) -> Platform:
    try:
        return PLATFORMS[platform_key]
    except KeyError as exc:
        raise ValueError(f"Unknown platform: {platform_key}") from exc


def platform_from_label(label: str) -> Platform:
    for platform in PLATFORMS.values():
        if platform.label.lower() == (label or "").strip().lower():
            return platform
    raise ValueError(f"Unknown platform: {label}")


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Enter a URL.")
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().split(":")[0]


def detect_platform(url: str) -> str | None:
    """Guess the platform from a URL, or None when it is not supported."""
    try:
        host = _host(normalize_url(url))
    except ValueError:
        return None
    for platform in PLATFORMS.values():
        for candidate in platform.hosts:
            if host == candidate or host.endswith("." + candidate):
                return platform.key
    return None


def ensure_platform(platform_key: str, url: str) -> Platform:
    platform = platform_for(platform_key)
    detected = detect_platform(url)
    if detected != platform.key:
        example = platform.single_placeholder
        raise ValueError(
            f"That URL is not a {platform.label} link. Example: {example}"
        )
    return platform


# ------------------------------------------------------------------ media ids


def media_id(platform_key: str, url: str) -> str | None:
    platform_for(platform_key)
    if platform_key == "facebook":
        for pattern in _FB_ID_PATTERNS:
            match = pattern.search(url)
            if match:
                return match.group(1)
        return None

    if platform_key == "instagram":
        match = _IG_ID_PATTERN.search(urlparse(url).path)
        return match.group(1) if match else None

    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    path = parsed.path
    if host.endswith("youtu.be"):
        segment = path.strip("/").split("/")[0]
        return segment if _YT_ID_RE.match(segment) else None
    for prefix in ("/shorts/", "/live/", "/embed/", "/v/"):
        if path.startswith(prefix):
            segment = path[len(prefix):].split("/")[0]
            return segment if _YT_ID_RE.match(segment) else None
    if path.rstrip("/") in ("/watch", ""):
        values = parse_qs(parsed.query).get("v")
        if values and _YT_ID_RE.match(values[0]):
            return values[0]
    return None


def canonical_url(platform_key: str, item_id: str) -> str:
    platform_for(platform_key)
    if platform_key == "facebook":
        return f"https://www.facebook.com/reel/{item_id}"
    if platform_key == "instagram":
        return f"https://www.instagram.com/p/{item_id}/"
    return f"https://www.youtube.com/watch?v={item_id}"


def item_key(platform_key: str, item_id: str) -> str:
    """Stable key used for de-duplication and history lookups."""
    return f"{platform_key}:{item_id}"


# ------------------------------------------------------------------- targets


def _facebook_profile_base(url: str) -> str:
    segments = [part for part in urlparse(url).path.split("/") if part]
    if not segments:
        raise ValueError("Use a profile or page URL, for example https://www.facebook.com/somepage")
    first = segments[0]
    lowered = first.lower()
    if lowered in _FB_SINGLE_PATHS:
        raise ValueError(
            "That is a single Reel link. Choose 'Single URL' mode and paste it there, or paste the "
            "profile/page URL for a full scan."
        )
    if lowered in _FB_BLOCKED_PATHS:
        raise ValueError("That Facebook URL is not a public profile or page.")
    if lowered == "profile.php":
        raise ValueError(
            "Numeric profile.php links are not supported. Copy the page's vanity URL "
            "(facebook.com/<name>) instead."
        )
    return f"https://www.facebook.com/{first}"


def _youtube_channel_base(url: str) -> str:
    segments = [part for part in urlparse(url).path.split("/") if part]
    if not segments:
        raise ValueError("Use a channel URL, for example https://www.youtube.com/@channel")
    first = segments[0]
    if first.lower() in _YT_NON_CHANNEL:
        raise ValueError(
            "That is a single video link. Choose 'Single URL' mode and paste it there, or paste the "
            "channel URL for a full scan."
        )
    if first.startswith("@") and len(first) > 1:
        return f"https://www.youtube.com/{first}"
    if first.lower() in {"c", "user", "channel"} and len(segments) >= 2:
        return f"https://www.youtube.com/{first}/{segments[1]}"
    raise ValueError(
        "That is not a YouTube channel URL. Use https://www.youtube.com/@channel, /c/, /user/ "
        "or /channel/ links."
    )


def _instagram_profile_base(url: str) -> str:
    segments = [part for part in urlparse(url).path.split("/") if part]
    if not segments:
        raise ValueError("Use a profile URL, for example https://www.instagram.com/username")
    first = segments[0]
    lowered = first.lower()
    if lowered in _IG_SINGLE_PATHS:
        raise ValueError(
            "That is a single post link. Choose 'Single URL' mode and paste it there, or paste the "
            "profile URL for a full scan."
        )
    if lowered in _IG_BLOCKED_PATHS:
        raise ValueError("That Instagram URL is not a public profile.")
    if not re.fullmatch(r"[A-Za-z0-9_.]{1,30}", first):
        raise ValueError(
            "Use the profile's plain URL, for example https://www.instagram.com/username"
        )
    return f"https://www.instagram.com/{first}"


def collection_targets(platform_key: str, url: str) -> list[str]:
    """Pages that must be opened to enumerate a profile's or channel's media."""
    platform = ensure_platform(platform_key, url)
    if platform.key == "facebook":
        return [f"{_facebook_profile_base(url).rstrip('/')}/reels/"]
    if platform.key == "instagram":
        return [f"{_instagram_profile_base(url).rstrip('/')}/reels/"]
    base = _youtube_channel_base(url)
    return [f"{base}/videos", f"{base}/shorts"]


# --------------------------------------------------------------- url guessing


def url_mode(url: str) -> tuple[str, str] | None:
    """(platform key, mode) guessed from a URL, or None when the link is not recognised.

    A link whose media id parses is a single item; one that yields collection pages is a
    profile/channel. Anything else stays undetected, so the UI keeps whatever the user picked.
    """
    key = detect_platform(url)
    if key is None:
        return None
    try:
        if media_id(key, normalize_url(url)):
            return key, MODE_SINGLE
    except ValueError:
        return None
    try:
        collection_targets(key, url)
    except ValueError:
        return None
    return key, MODE_COLLECTION


# --------------------------------------------------------------------- items


def single_item(platform_key: str, url: str) -> dict:
    """Build a media item from a single Reel or video URL."""
    platform = ensure_platform(platform_key, url)
    item_id = media_id(platform.key, url)
    if not item_id:
        if platform.key == "facebook":
            raise ValueError(
                "That is not a single Facebook Reel or video URL. Use a link like "
                "https://www.facebook.com/reel/<id> or https://www.facebook.com/watch/?v=<id>."
            )
        if platform.key == "instagram":
            raise ValueError(
                "That is not a single Instagram post URL. Use a link like "
                "https://www.instagram.com/reel/<code>/ or https://www.instagram.com/p/<code>/."
            )
        raise ValueError(
            "That is not a single YouTube video URL. Use a link like "
            "https://www.youtube.com/watch?v=<id> or https://youtu.be/<id>."
        )
    return {
        "platform": platform.key,
        "reel_id": item_id,
        "url": canonical_url(platform.key, item_id),
        "author": "",
        "caption": "",
        "views": 0,
        "order": 1,
    }
