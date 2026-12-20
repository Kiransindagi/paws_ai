"""Privacy-safe browser tab models, title cleaning, and URL sanitization."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

_BROWSER_SUFFIX_RE = re.compile(
    r"(?:\s+and\s+\d+\s+more\s+pages?)?\s*[-—|]\s*"
    r"(?:personal|work|profile\s*\d+|inprivate|incognito|guest)?\s*"
    r"(?:[-—|]\s*)?"
    r"(?:microsoft\s+edge|google\s+chrome|mozilla\s+firefox|brave|arc|opera|vivaldi|chromium)"
    r"\s*$",
    re.IGNORECASE,
)

_TRAILING_PROFILE_RE = re.compile(
    r"\s*[-—|]\s*(?:personal|work|profile\s*\d+)\s*$",
    re.IGNORECASE,
)

_DOMAIN_RE = re.compile(
    r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)*\."
    r"(?:com|org|io|dev|ai|edu|gov|net|app|tv|co|me|info|uk|de|fr|in))\b",
    re.IGNORECASE,
)

_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)

_KNOWN_OCR_DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "instagram.com",
    "facebook.com",
    "x.com",
    "twitter.com",
    "tiktok.com",
    "threads.net",
    "pinterest.com",
    "snapchat.com",
    "github.com",
    "arxiv.org",
    "mail.google.com",
    "docs.google.com",
    "scholar.google.com",
    "semanticscholar.org",
    "stackoverflow.com",
    "leetcode.com",
    "coursera.org",
    "udemy.com",
    "kaggle.com",
    "chatgpt.com",
    "claude.ai",
    "netflix.com",
    "twitch.tv",
    "open.spotify.com",
    "spotify.com",
    "disneyplus.com",
    "primevideo.com",
    "reddit.com",
    "notion.so",
    "figma.com",
    "canva.com",
    "linear.app",
    "jira.atlassian.com",
    "slack.com",
    "discord.com",
    "web.whatsapp.com",
    "web.telegram.org",
    "teams.microsoft.com",
    "amazon.com",
    "linkedin.com",
    "maps.google.com",
    "openstreetmap.org",
    "eatclub.in",
    "swiggy.com",
    "zomato.com",
    "flipkart.com",
    "myntra.com",
    "magicbricks.com",
    "99acres.com",
    "nobroker.in",
    "housing.com",
    "zillow.com",
    "naukri.com",
    "internshala.com",
    "wellfound.com",
    "indeed.com",
    "glassdoor.com",
    "perplexity.ai",
    "huggingface.co",
    "medium.com",
    "substack.com",
    "dev.to",
    "news.ycombinator.com",
    "calendar.google.com",
    "drive.google.com",
    "sheets.google.com",
    "slides.google.com",
    "trello.com",
    "asana.com",
    "google.com",
)

_BLOCKED_SCHEMES: frozenset[str] = frozenset(
    {
        "chrome",
        "edge",
        "about",
        "file",
        "javascript",
        "data",
        "view-source",
        "devtools",
        "chrome-extension",
        "extension",
        "moz-extension",
        "brave",
        "opera",
        "vivaldi",
        "blob",
    }
)

_SENSITIVE_PATH_MARKERS: tuple[str, ...] = (
    "/login",
    "/signin",
    "/sign-in",
    "/log-in",
    "/oauth",
    "/password",
    "/auth/",
    "/2fa",
    "/mfa",
    "/checkout",
    "/billing",
    "/account/security",
    "/reset-password",
)

_TITLE_DOMAIN_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("youtube", "youtu.be"), "youtube.com"),
    (("instagram",), "instagram.com"),
    (("facebook",), "facebook.com"),
    (("x / twitter", "twitter", "on x:"), "x.com"),
    (("tiktok",), "tiktok.com"),
    (("threads",), "threads.net"),
    (("pinterest",), "pinterest.com"),
    (("snapchat",), "snapchat.com"),
    (("gmail",), "mail.google.com"),
    (("outlook.live.com", "outlook on the web", "outlook web"), "outlook.live.com"),
    (("whatsapp",), "web.whatsapp.com"),
    (("discord",), "discord.com"),
    (("slack",), "slack.com"),
    (("telegram",), "web.telegram.org"),
    (("google docs",), "docs.google.com"),
    (("google scholar", "scholar.google"), "scholar.google.com"),
    (("semantic scholar", "semanticscholar.org"), "semanticscholar.org"),
    (("arxiv",), "arxiv.org"),
    (("github",), "github.com"),
    (("stackoverflow", "stack overflow"), "stackoverflow.com"),
    (("leetcode",), "leetcode.com"),
    (("kaggle",), "kaggle.com"),
    (("docs.python.org", "python documentation"), "docs.python.org"),
    (("mdn web docs", "developer.mozilla.org"), "developer.mozilla.org"),
    (("wikipedia",), "wikipedia.org"),
    (("chatgpt",), "chatgpt.com"),
    (("claude",), "claude.ai"),
    (("gemini",), "gemini.google.com"),
    (("google meet", "meet.google.com"), "meet.google.com"),
    (("notion",), "notion.so"),
    (("figma",), "figma.com"),
    (("canva",), "canva.com"),
    (("linkedin",), "linkedin.com"),
    (("reddit",), "reddit.com"),
    (("netflix",), "netflix.com"),
    (("disney+", "disney plus"), "disneyplus.com"),
    (("prime video",), "primevideo.com"),
    (("spotify",), "open.spotify.com"),
    (("twitch",), "twitch.tv"),
    (("amazon",), "amazon.com"),
    (("coursera",), "coursera.org"),
    (("udemy",), "udemy.com"),
    (("freecodecamp",), "freecodecamp.org"),
    (("khan academy",), "khanacademy.org"),
    (("openreview",), "openreview.net"),
    (("pubmed",), "pubmed.ncbi.nlm.nih.gov"),
    (("papers with code", "paperswithcode"), "paperswithcode.com"),
    (("google maps", "maps.google"), "maps.google.com"),
    (("openstreetmap",), "openstreetmap.org"),
    (("eatclub",), "eatclub.in"),
    (("swiggy",), "swiggy.com"),
    (("zomato",), "zomato.com"),
    (("flipkart",), "flipkart.com"),
    (("myntra",), "myntra.com"),
    (("magicbricks",), "magicbricks.com"),
    (("99acres",), "99acres.com"),
    (("nobroker",), "nobroker.in"),
    (("housing.com",), "housing.com"),
    (("zillow",), "zillow.com"),
    (("naukri",), "naukri.com"),
    (("internshala",), "internshala.com"),
    (("wellfound",), "wellfound.com"),
    (("indeed",), "indeed.com"),
    (("glassdoor",), "glassdoor.com"),
    (("perplexity",), "perplexity.ai"),
    (("hugging face", "huggingface"), "huggingface.co"),
    (("medium.com", " - medium"), "medium.com"),
    (("substack",), "substack.com"),
    (("dev community", "dev.to"), "dev.to"),
    (("hacker news",), "news.ycombinator.com"),
    (("google calendar",), "calendar.google.com"),
    (("google drive",), "drive.google.com"),
    (("google sheets",), "sheets.google.com"),
    (("google slides",), "slides.google.com"),
    (("trello",), "trello.com"),
    (("asana",), "asana.com"),
    (("jira",), "jira.atlassian.com"),
    (("linear",), "linear.app"),
    (("google search",), "google.com"),
)

_SITE_DISPLAY_NAMES: dict[str, str] = {
    "instagram.com": "Instagram",
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "github.com": "GitHub",
    "mail.google.com": "Gmail",
    "docs.google.com": "Google Docs",
    "x.com": "X",
    "twitter.com": "X",
    "facebook.com": "Facebook",
    "reddit.com": "Reddit",
    "linkedin.com": "LinkedIn",
    "tiktok.com": "TikTok",
    "threads.net": "Threads",
    "pinterest.com": "Pinterest",
    "snapchat.com": "Snapchat",
    "netflix.com": "Netflix",
    "twitch.tv": "Twitch",
    "open.spotify.com": "Spotify",
    "spotify.com": "Spotify",
    "disneyplus.com": "Disney+",
    "primevideo.com": "Prime Video",
    "amazon.com": "Amazon",
    "chatgpt.com": "ChatGPT",
    "openai.com": "OpenAI",
    "claude.ai": "Claude",
    "gemini.google.com": "Gemini",
    "arxiv.org": "arXiv",
    "scholar.google.com": "Google Scholar",
    "semanticscholar.org": "Semantic Scholar",
    "openreview.net": "OpenReview",
    "paperswithcode.com": "Papers with Code",
    "pubmed.ncbi.nlm.nih.gov": "PubMed",
    "stackoverflow.com": "Stack Overflow",
    "wikipedia.org": "Wikipedia",
    "figma.com": "Figma",
    "canva.com": "Canva",
    "notion.so": "Notion",
    "coursera.org": "Coursera",
    "udemy.com": "Udemy",
    "khanacademy.org": "Khan Academy",
    "freecodecamp.org": "freeCodeCamp",
    "web.whatsapp.com": "WhatsApp",
    "web.telegram.org": "Telegram",
    "discord.com": "Discord",
    "slack.com": "Slack",
    "teams.microsoft.com": "Microsoft Teams",
    "meet.google.com": "Google Meet",
    "outlook.live.com": "Outlook Web",
    "outlook.office.com": "Outlook Web",
    "outlook.office365.com": "Outlook Web",
    "docs.python.org": "Python Docs",
    "developer.mozilla.org": "MDN Web Docs",
    "leetcode.com": "LeetCode",
    "kaggle.com": "Kaggle",
    "maps.google.com": "Google Maps",
    "openstreetmap.org": "OpenStreetMap",
    "eatclub.in": "EatClub",
    "swiggy.com": "Swiggy",
    "zomato.com": "Zomato",
    "flipkart.com": "Flipkart",
    "myntra.com": "Myntra",
    "magicbricks.com": "MagicBricks",
    "99acres.com": "99acres",
    "nobroker.in": "NoBroker",
    "housing.com": "Housing.com",
    "zillow.com": "Zillow",
    "naukri.com": "Naukri",
    "internshala.com": "Internshala",
    "wellfound.com": "Wellfound",
    "indeed.com": "Indeed",
    "glassdoor.com": "Glassdoor",
    "perplexity.ai": "Perplexity",
    "huggingface.co": "Hugging Face",
    "medium.com": "Medium",
    "substack.com": "Substack",
    "dev.to": "DEV Community",
    "news.ycombinator.com": "Hacker News",
    "calendar.google.com": "Google Calendar",
    "drive.google.com": "Google Drive",
    "sheets.google.com": "Google Sheets",
    "slides.google.com": "Google Slides",
    "trello.com": "Trello",
    "asana.com": "Asana",
    "jira.atlassian.com": "Jira",
    "linear.app": "Linear",
    "google.com": "Google",
}


@dataclass(frozen=True)
class BrowserTabContext:
    """Minimal, privacy-safe active browser tab metadata."""

    browser: str
    domain: str
    page_title: str
    url: str = ""
    observed_at: datetime | None = None
    source: str = "window_title"
    tab_id: int | None = None


def clean_browser_window_title(raw_title: str) -> str:
    """Strip trailing browser and profile suffixes from a browser window title."""
    cleaned = raw_title.strip()
    if not cleaned:
        return ""
    for _ in range(2):
        updated = _BROWSER_SUFFIX_RE.sub("", cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
    cleaned = _TRAILING_PROFILE_RE.sub("", cleaned).strip()
    return cleaned


def _is_valid_public_host(host: str) -> bool:
    if not host or "." not in host:
        return False
    if host.endswith(".local") or host in {"localhost"}:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if ip.is_private or ip.is_loopback or ip.is_reserved or ip.is_link_local:
            return False
    if any(ch.isspace() for ch in host):
        return False
    if not re.fullmatch(r"[a-z0-9.-]+", host):
        return False
    return not (host.startswith(".") or host.endswith(".") or ".." in host)


def sanitize_url_and_domain(
    raw_url: str,
    *,
    include_url_path: bool = False,
) -> tuple[str, str]:
    """Extract a privacy-safe ``(domain, sanitized_url)`` tuple.

    Rejects internal browser schemes, local IP addresses, and strips all query
    parameters, fragments, and userinfo. Sensitive auth/payment paths suppress
    the URL path while preserving only the domain.
    """
    text = raw_url.strip()
    if not text or any(ch.isspace() for ch in text):
        return "", ""

    lowered = text.casefold()
    if "://" in lowered:
        scheme = lowered.split("://", 1)[0].strip()
        if scheme in _BLOCKED_SCHEMES or scheme not in {"http", "https"}:
            return "", ""
        candidate = text
    else:
        # Handle address-bar strings like "about:blank", "edge://...", or "github.com/org/repo"
        first_colon = lowered.find(":")
        first_slash = lowered.find("/")
        if first_colon > 0 and (first_slash < 0 or first_colon < first_slash):
            prefix = lowered[:first_colon]
            if prefix in _BLOCKED_SCHEMES or prefix in {"mailto", "tel"}:
                return "", ""
            # Might be host:port
            after = lowered[first_colon + 1 : first_slash if first_slash > 0 else len(lowered)]
            if not after.isdigit():
                return "", ""
        candidate = f"https://{text}"

    try:
        parts = urlsplit(candidate)
    except ValueError:
        return "", ""

    if parts.scheme.casefold() not in {"http", "https"}:
        return "", ""

    host = (parts.hostname or "").strip().casefold().removesuffix(".")
    if host.startswith("www."):
        host = host[4:]

    if not _is_valid_public_host(host):
        return "", ""

    if not include_url_path:
        return host, ""

    path = parts.path or ""
    path_lower = path.casefold()
    if any(marker in path_lower for marker in _SENSITIVE_PATH_MARKERS):
        return host, ""

    clean_path = path[:120]
    sanitized = (
        f"https://{host}{clean_path}" if clean_path and clean_path != "/" else f"https://{host}"
    )
    return host, sanitized


def infer_domain_from_title(clean_title: str) -> str:
    """Conservatively infer a website domain from a cleaned browser window title."""
    title_lower = clean_title.strip().casefold()
    if not title_lower:
        return ""
    for markers, domain in _TITLE_DOMAIN_HINTS:
        if any(marker in title_lower for marker in markers):
            return domain
    match = _DOMAIN_RE.search(clean_title)
    if match:
        host, _ = sanitize_url_and_domain(match.group(1), include_url_path=False)
        return host
    return ""


def extract_domain_from_ocr_text(ocr_text: str | None) -> str:
    """Extract the first privacy-safe public domain visible in filtered OCR text."""
    if not ocr_text or not ocr_text.strip():
        return ""
    for url_match in _URL_RE.finditer(ocr_text):
        raw = url_match.group(0).rstrip(".,;:)]}>")
        host, _ = sanitize_url_and_domain(raw, include_url_path=False)
        if host:
            return host
    lowered = ocr_text.casefold()
    for known in _KNOWN_OCR_DOMAINS:
        if re.search(rf"(?<![a-z0-9.-]){re.escape(known)}(?![a-z0-9-])", lowered):
            host, _ = sanitize_url_and_domain(known, include_url_path=False)
            if host:
                return host
    return ""


def site_display_name(domain: str) -> str:
    """Return a clean human-readable website name for ``domain`` (never a raw URL)."""
    host = (domain or "").strip().casefold().removeprefix("www.").removesuffix(".")
    if not host:
        return ""
    if host in _SITE_DISPLAY_NAMES:
        return _SITE_DISPLAY_NAMES[host]
    for pattern, label in _SITE_DISPLAY_NAMES.items():
        if host.endswith(f".{pattern}"):
            return label
    parts = [p for p in host.split(".") if p and p not in {"www", "m", "web", "app"}]
    if not parts:
        return host.title()
    root = parts[-2] if len(parts) >= 2 else parts[0]
    return root.replace("-", " ").title()


def domain_matches(domain: str, pattern: str) -> bool:
    """Return True if ``domain`` equals or is a subdomain of ``pattern``."""
    host = domain.strip().casefold().removeprefix("www.").removesuffix(".")
    pat = pattern.strip().casefold().removeprefix("www.").removesuffix(".")
    if not host or not pat:
        return False
    return host == pat or host.endswith(f".{pat}")
