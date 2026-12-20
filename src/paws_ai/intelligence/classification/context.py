"""Privacy-safe contextual signal extraction for activity classification.

Never classifies a window solely from its executable name or bare domain.
Extracts normalized app roles, platform hints, generic topic tags, and
privacy-safe evidence descriptors (never persisting raw OCR text).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from paws_ai.core.taxonomy import ActivityCategory
from paws_ai.intelligence.models import ActivityClassification, ClassificationSource
from paws_ai.monitoring.browser.models import (
    clean_browser_window_title,
    infer_domain_from_title,
    site_display_name,
)
from paws_ai.monitoring.capture.app_identity import BROWSER_PROCESSES
from paws_ai.monitoring.models import ActivityObservation

_BROWSER_PROCESSES = BROWSER_PROCESSES
_IDE_PROCESSES = frozenset(
    {
        "code.exe",
        "antigravity ide.exe",
        "cursor.exe",
        "pycharm64.exe",
        "pycharm.exe",
        "idea64.exe",
        "devenv.exe",
        "zed.exe",
        "sublime_text.exe",
        "webstorm64.exe",
        "clion64.exe",
    }
)
_TERMINAL_PROCESSES = frozenset(
    {
        "windowsterminal.exe",
        "wt.exe",
        "pwsh.exe",
        "powershell.exe",
        "cmd.exe",
        "mintty.exe",
        "wezterm-gui.exe",
        "alacritty.exe",
        "conhost.exe",
    }
)
_AI_ASSISTANT_APPS = frozenset(
    {
        "chatgpt classic.exe",
        "chatgpt.exe",
        "claude.exe",
    }
)
_DESIGN_APPS = frozenset(
    {
        "figma.exe",
        "photoshop.exe",
        "illustrator.exe",
        "blender.exe",
        "canva.exe",
        "affinity.exe",
    }
)
_WRITING_APPS = frozenset(
    {
        "winword.exe",
        "obsidian.exe",
        "notion.exe",
        "onenote.exe",
        "typora.exe",
        "wordpad.exe",
    }
)
_DATA_APPS = frozenset(
    {
        "excel.exe",
        "powerbi.exe",
        "pbidesktop.exe",
        "tableau.exe",
        "rstudio.exe",
    }
)
_MEETING_APPS = frozenset(
    {
        "zoom.exe",
        "webex.exe",
    }
)
_CHAT_APPS = frozenset(
    {
        "slack.exe",
        "discord.exe",
        "outlook.exe",
        "thunderbird.exe",
        "telegram.exe",
        "whatsapp.exe",
        "teams.exe",
        "ms-teams.exe",
    }
)

_BROWSER_SUFFIX_RE = re.compile(
    r"\s*[-—|]\s*(?:microsoft\s+edge|google\s+chrome|mozilla\s+firefox|brave|arc|opera|personal)\s*$",
    re.IGNORECASE,
)
_DOMAIN_RE = re.compile(
    r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|io|dev|ai|edu|gov|net|app))\b",
    re.IGNORECASE,
)
_CODE_FILE_RE = re.compile(
    r"\b[\w.-]+\.(?:py|ts|tsx|js|jsx|rs|go|cpp|cc|c|h|hpp|java|cs|rb|php|sql|html|css|scss|toml|yaml|yml|json|sh|ps1)\b",
    re.IGNORECASE,
)
_DOC_FILE_RE = re.compile(
    r"\b[\w.-]+\.(?:md|markdown|rst|txt|docx|odt|tex)\b",
    re.IGNORECASE,
)
_DATA_FILE_RE = re.compile(
    r"\b[\w.-]+\.(?:ipynb|csv|parquet|xlsx|pbix)\b",
    re.IGNORECASE,
)

# Educational vs entertainment cues for video/browser platforms
_LEARNING_VIDEO_CUES = (
    "tutorial",
    "for beginners",
    "course",
    "lecture",
    "explained",
    "crash course",
    "bootcamp",
    "workshop",
    "lesson",
    "walkthrough",
    "how to",
    "full guide",
    "deep dive",
    "programming",
    "coding",
    "python",
    "javascript",
    "typescript",
    "machine learning",
    "deep learning",
    "neural network",
    "transformer",
    "algorithm",
    "data structures",
    "system design",
    "calculus",
    "linear algebra",
    "statistics",
    "sql ",
    "docker",
    "kubernetes",
    "git ",
    "stanford",
    "mit ocw",
    "3blue1brown",
    "freecodecamp",
    "cs50",
    "andrew ng",
    "karpathy",
    "certification",
    "study",
)
_ENTERTAINMENT_CUES = (
    "funny",
    "movie",
    "scene",
    "scenes",
    "trailer",
    "comedy",
    "prank",
    "vlog",
    "music video",
    "music",
    "official video",
    "official audio",
    "lyrics",
    "gameplay",
    "let's play",
    "walkthrough part",
    "highlights",
    "reaction",
    "memes",
    "meme",
    "shorts",
    "episode",
    "season ",
    "netflix",
    "stand-up",
    "stand up",
    "standup",
    "soundtrack",
    "song",
    "album",
    "twitch stream",
    "live stream",
)
_MUSIC_CUES = ("music", "song", "album", "lyrics", "soundtrack", "official audio", "music video")
_RESEARCH_CUES = (
    "arxiv",
    "doi:",
    "preprint",
    "attention is all you need",
    "conference paper",
    "journal article",
    "proceedings",
    "scholar.google",
    "google scholar",
    "semantic scholar",
    "semanticscholar",
    "pubmed",
    "ieee",
    "acm digital",
    "neurips",
    "icml",
    "iclr",
    "cvpr",
    "openreview",
    "papers with code",
    "literature review",
    "methodology",
    "bibliography",
    "citation",
    "whitepaper",
    "research paper",
    "abstract",
    "empirical study",
)
_DOCS_READING_CUES = (
    "documentation",
    "reference",
    "user guide",
    "study guide",
    "lecture notes",
    "specification",
    "reading",
    "view only",
    "read only",
)
_GITHUB_ISSUE_CUES = (
    "issues",
    "issue #",
    "/issues",
    "projects",
    "/projects",
    "milestone",
    "kanban",
    "board",
    "triage",
)
_GITHUB_DOCS_CUES = (
    "readme",
    "wiki",
    "/wiki",
    "documentation",
    "docs/",
    "guide",
    "tutorial",
)
_GITHUB_REVIEW_CUES = (
    "pull request",
    "pull requests",
    "/pull",
    "commit",
    "code review",
)
_RESEARCH_PORTAL_DOMAINS = (
    "openreview.net",
    "pubmed.ncbi.nlm.nih.gov",
    "ieeexplore.ieee.org",
    "dl.acm.org",
    "paperswithcode.com",
    "sciencedirect.com",
    "springer.com",
    "nature.com",
)
_DOCS_CUES = (
    "docs.python.org",
    "developer.mozilla.org",
    "mdn web docs",
    "mdn",
    "readthedocs",
    "api reference",
    "documentation",
    "reference guide",
    "specification",
    "rfc ",
    "user guide",
    "developer guide",
    "changelog",
    "release notes",
    "pytorch.org/docs",
    "scikit-learn.org",
    "fastapi.tiangolo",
    "doc.qt.io",
)
_DEBUGGING_CUES = (
    "pytest",
    "traceback",
    "assertionerror",
    "typeerror",
    "valueerror",
    "attributeerror",
    "keyerror",
    "importerror",
    "modulenotfounderror",
    "syntaxerror",
    "exception",
    "stack trace",
    "breakpoint",
    "debugger",
    "pdb",
    "gdb",
    "segfault",
    "failed",
    "error:",
    "fix bug",
    "bugfix",
    "debug",
    "unit test",
)
_TERMINAL_CODING_CUES = (
    "git ",
    "npm ",
    "node ",
    "pip ",
    "python ",
    "cargo ",
    "rustc",
    "docker ",
    "kubectl ",
    "uvicorn",
    "ruff ",
    "mypy ",
    "make ",
    "cmake",
    "build",
    "compile",
    "virtualenv",
    ".venv",
    "def ",
    "class ",
    "import ",
)
_DATA_ANALYSIS_CUES = (
    "pandas",
    "numpy",
    "dataframe",
    "dataset",
    "jupyter",
    "notebook",
    "regression",
    "classification model",
    "model training",
    "scatter plot",
    "histogram",
    "pivot table",
    "power bi",
    "tableau",
    "sql query",
    "metrics",
    "cohort",
    "matplotlib",
    "seaborn",
    "scikit",
    "pytorch",
    "tensorflow",
    "eval",
)
_AI_LEARNING_CUES = (
    "neural network",
    "transformer",
    "machine learning",
    "deep learning",
    "explain",
    "what is",
    "how does",
    "understand",
    "learn",
    "concept",
    "algorithm",
    "intuition",
    "study",
    "quiz",
    "flashcard",
    "math",
    "calculus",
    "probability",
    "statistics",
    "python",
    "sql",
    "architecture",
    "summarize",
    "tutorial",
)
_SOCIAL_PLATFORMS = (
    "x / twitter",
    "twitter",
    "instagram",
    "tiktok",
    "facebook",
    "threads",
    "pinterest",
    "snapchat",
)
_MEETING_CUES = (
    "google meet",
    "zoom meeting",
    "teams meeting",
    "huddle",
    "standup",
    "video call",
    "joining meeting",
    "meet.google.com",
)
_JOB_SEARCH_CUES = (
    "job opening",
    "job search",
    "jobs in ",
    "job portal",
    "job listing",
    "linkedin jobs",
    "internship",
    "internships",
    "hiring",
    "naukri",
    "internshala",
    "wellfound",
    "indeed",
    "glassdoor",
    "greenhouse",
    "lever.co",
    "career opportunities",
    "resume builder",
    "resume",
    "cover letter",
    "placement",
    "application status",
    "interview scheduled",
    "apply now",
    "careers",
)
_PLANNING_DOMAINS = (
    "calendar.google.com",
    "drive.google.com",
    "trello.com",
    "asana.com",
    "jira.atlassian.com",
    "linear.app",
)
_MAPS_CUES = (
    "google maps",
    "maps.google",
    "openstreetmap",
    "directions",
)
_MARKET_RESEARCH_CUES = (
    "startup map",
    "startups",
    "crunchbase",
    "product hunt",
    "y combinator",
)
_PROPERTY_SEARCH_CUES = (
    "for rent",
    "1 bhk",
    "2 bhk",
    "3 bhk",
    "bhk",
    "apartment",
    "floor plan",
    "real estate",
    "magicbricks",
    "99acres",
    "nobroker",
    "housing.com",
    "zillow",
)
_SHOPPING_CUES = (
    "food delivery",
    "eatclub",
    "swiggy",
    "zomato",
    "uber eats",
    "doordash",
    "amazon",
    "flipkart",
    "myntra",
    "shopping cart",
    "order online",
)
_BLOG_READING_DOMAINS = (
    "medium.com",
    "substack.com",
    "dev.to",
    "news.ycombinator.com",
)
_BLOG_READING_CUES = (
    "techcrunch",
    "the verge",
    "blog",
    "article",
)
_MEDIA_PLAYER_APPS = frozenset(
    {
        "vlc.exe",
        "spotify.exe",
        "wmplayer.exe",
        "microsoft.media.player.exe",
    }
)
_PDF_VIEWER_APPS = frozenset(
    {
        "acrobat.exe",
        "acrord32.exe",
        "sumatrapdf.exe",
        "foxitpdfreader.exe",
    }
)
_NOTE_EDITOR_APPS = frozenset(
    {
        "notepad.exe",
        "notepad++.exe",
    }
)
_YOUTUBE_STRIP_RE = re.compile(
    r"(?:^\s*youtube\s*[-—|:·]?\s*|\s*[-—|:·]?\s*youtube\s*$)",
    re.IGNORECASE,
)
_AI_STRIP_RE = re.compile(
    r"(?:^\s*(?:google\s+gemini|gemini|chatgpt\s+classic|chatgpt|claude|perplexity)\s*[-—|:·]?\s*"
    r"|\s*[-—|:·]?\s*(?:google\s+gemini|gemini|chatgpt\s+classic|chatgpt|claude|perplexity)\s*$)",
    re.IGNORECASE,
)
_WRITING_CUES = (
    "google docs",
    "notion",
    "obsidian",
    "draft",
    "essay",
    "blog post",
    "proposal",
    "notes",
    "meeting notes",
    "article draft",
    "readme",
    "documentation draft",
)
_DESIGN_CUES = (
    "figma",
    "wireframe",
    "prototype",
    "ui kit",
    "design system",
    "mockup",
    "blender",
    "photoshop",
    "illustrator",
    "canva",
    "storyboard",
)

# Generic privacy-safe topic labels inferred from matched cues (never raw OCR dumps).
_TOPIC_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("neural network", "transformer", "attention is all you need"), "Neural Networks"),
    (("machine learning", "deep learning", "scikit", "pytorch", "tensorflow"), "Machine Learning"),
    (("python", ".py", "pytest", "pandas", "numpy"), "Python"),
    (("javascript", "typescript", ".ts", ".js", "node ", "npm "), "JavaScript / TypeScript"),
    (("sql", "dataframe", "dataset", "pivot table", "power bi", "tableau"), "Data Analysis"),
    (("algorithm", "data structures", "calculus", "linear algebra", "statistics"), "CS & Math"),
    (("docker", "kubernetes", "kubectl", "ci/cd"), "DevOps"),
    (("system design", "architecture"), "System Design"),
    (("git ", "ruff", "mypy"), "Software Engineering"),
    (("arxiv", "doi:", "preprint", "research paper", "conference paper"), "Research Paper"),
    (("docs.python.org", "mdn", "api reference", "documentation", "readthedocs"), "Documentation"),
    (("figma", "wireframe", "prototype", "ui kit", "design system"), "UI / UX Design"),
)

_GENERIC_WINDOW_TITLES = frozenset(
    {
        "",
        "new tab",
        "untitled",
        "home",
        "welcome",
        "powershell",
        "windows powershell",
        "command prompt",
        "terminal",
        "youtube",
        "gmail",
        "github",
        "google docs",
        "chatgpt",
        "chatgpt classic",
        "claude",
        "gemini",
        "google",
        "search",
        "settings",
        "microsoft edge",
        "google chrome",
        "firefox",
        "antigravity ide",
        "visual studio code",
        "loading...",
    }
)


@dataclass(frozen=True)
class ObservationSignals:
    """Normalized, privacy-safe signals extracted from an activity observation."""

    process_lower: str
    app_role: str
    clean_title: str
    title_lower: str
    platform: str
    domain: str
    has_ocr: bool
    has_meaningful_title: bool
    topic: str
    is_generic_title: bool
    page_title: str = ""
    browser_context_source: str = ""


def _clean_browser_title(raw_title: str) -> str:
    cleaned = clean_browser_window_title(raw_title)
    return _BROWSER_SUFFIX_RE.sub("", cleaned).strip()


def _detect_app_role(process_lower: str, title_lower: str) -> str:
    if process_lower in _BROWSER_PROCESSES:
        return "browser"
    if process_lower in _IDE_PROCESSES:
        return "ide"
    if process_lower in _TERMINAL_PROCESSES:
        return "terminal"
    if process_lower in _AI_ASSISTANT_APPS:
        return "ai_assistant"
    if process_lower in {"python.exe", "pythonw.exe"}:
        return "python_app"
    if process_lower in _DESIGN_APPS:
        return "design"
    if process_lower in _WRITING_APPS:
        return "writing"
    if process_lower in _DATA_APPS:
        return "data"
    if process_lower in _MEETING_APPS:
        return "meeting"
    if process_lower in _CHAT_APPS:
        return "communication"
    if process_lower == "explorer.exe":
        return "file_manager"
    if process_lower in {"systemsettings.exe", "taskmgr.exe", "control.exe"}:
        return "system"
    if "visual studio code" in title_lower or "antigravity ide" in title_lower:
        return "ide"
    if any(
        b in process_lower
        for b in ("microsoft edge", "google chrome", "mozilla firefox", "brave", "opera", "vivaldi")
    ):
        return "browser"
    return "other"


def _detect_platform(title_lower: str, domain: str) -> str:
    if "youtube" in title_lower or "youtube.com" in domain or "youtu.be" in domain:
        return "youtube"
    if "mail.google.com" in domain or "gmail" in title_lower:
        return "gmail"
    if any(
        d in domain for d in ("outlook.live.com", "outlook.office.com", "outlook.office365.com")
    ):
        return "outlook_web"
    if "scholar.google.com" in domain or "google scholar" in title_lower:
        return "google_scholar"
    if "semanticscholar.org" in domain or "semantic scholar" in title_lower:
        return "semantic_scholar"
    if "arxiv" in title_lower or "arxiv.org" in domain:
        return "arxiv"
    if any(d in domain for d in _RESEARCH_PORTAL_DOMAINS):
        return "research_portal"
    if "github" in title_lower or "github.com" in domain:
        return "github"
    if "stackoverflow" in title_lower or "stack overflow" in title_lower:
        return "stackoverflow"
    if "chatgpt" in title_lower or "openai.com" in domain or "chatgpt.com" in domain:
        return "chatgpt"
    if "claude" in title_lower or "claude.ai" in domain:
        return "claude"
    if "gemini" in title_lower or "gemini.google.com" in domain:
        return "gemini"
    if "perplexity" in title_lower or "perplexity.ai" in domain:
        return "perplexity"
    if any(p in title_lower for p in ("coursera", "udemy", "edx", "khan academy", "freecodecamp")):
        return "course_platform"
    if "wikipedia" in title_lower or "wikipedia.org" in domain:
        return "wikipedia"
    if any(d in title_lower or d in domain for d in ("docs.python.org", "mdn", "readthedocs")):
        return "documentation"
    if "docs.google.com" in domain or "google docs" in title_lower:
        return "google_docs"
    if "figma" in title_lower or "figma.com" in domain:
        return "figma"
    if "google meet" in title_lower or "meet.google.com" in domain:
        return "google_meet"
    if "linkedin" in title_lower or "linkedin.com" in domain:
        return "linkedin"
    if "reddit" in title_lower or "reddit.com" in domain:
        return "reddit"
    if any(
        d in domain
        for d in ("netflix.com", "twitch.tv", "spotify.com", "disneyplus.com", "primevideo.com")
    ) or any(p in title_lower for p in ("netflix", "twitch", "spotify", "disney+", "prime video")):
        return "streaming"
    if any(
        d in domain
        for d in (
            "instagram.com",
            "facebook.com",
            "x.com",
            "twitter.com",
            "tiktok.com",
            "threads.net",
            "pinterest.com",
            "snapchat.com",
        )
    ) or any(p in title_lower for p in _SOCIAL_PLATFORMS):
        return "social"
    return ""


def _resolve_site_name(signals: ObservationSignals, fallback: str) -> str:
    if signals.domain:
        named = site_display_name(signals.domain)
        if named:
            return named
    inferred = infer_domain_from_title(signals.clean_title)
    if inferred:
        named = site_display_name(inferred)
        if named:
            return named
    title_lower = signals.title_lower
    for marker, label in (
        ("instagram", "Instagram"),
        ("facebook", "Facebook"),
        ("tiktok", "TikTok"),
        ("threads", "Threads"),
        ("pinterest", "Pinterest"),
        ("snapchat", "Snapchat"),
        ("twitter", "X"),
        ("x / twitter", "X"),
        ("linkedin", "LinkedIn"),
        ("reddit", "Reddit"),
        ("netflix", "Netflix"),
        ("twitch", "Twitch"),
        ("spotify", "Spotify"),
        ("disney+", "Disney+"),
        ("prime video", "Prime Video"),
        ("chatgpt", "ChatGPT"),
        ("claude", "Claude"),
        ("gemini", "Gemini"),
        ("perplexity", "Perplexity"),
        ("google maps", "Google Maps"),
        ("openstreetmap", "OpenStreetMap"),
        ("eatclub", "EatClub"),
        ("swiggy", "Swiggy"),
        ("zomato", "Zomato"),
        ("flipkart", "Flipkart"),
        ("myntra", "Myntra"),
        ("amazon", "Amazon"),
        ("magicbricks", "MagicBricks"),
        ("99acres", "99acres"),
        ("nobroker", "NoBroker"),
        ("housing.com", "Housing.com"),
        ("zillow", "Zillow"),
        ("naukri", "Naukri"),
        ("internshala", "Internshala"),
        ("wellfound", "Wellfound"),
        ("indeed", "Indeed"),
        ("glassdoor", "Glassdoor"),
        ("medium", "Medium"),
        ("substack", "Substack"),
        ("hacker news", "Hacker News"),
        ("google calendar", "Google Calendar"),
        ("google drive", "Google Drive"),
        ("google sheets", "Google Sheets"),
        ("google slides", "Google Slides"),
        ("trello", "Trello"),
        ("asana", "Asana"),
        ("jira", "Jira"),
        ("linear", "Linear"),
        ("coursera", "Coursera"),
        ("udemy", "Udemy"),
        ("khan academy", "Khan Academy"),
        ("freecodecamp", "freeCodeCamp"),
        ("figma", "Figma"),
        ("canva", "Canva"),
    ):
        if marker in title_lower:
            return label
    return fallback


def _infer_topic(combined_lower: str) -> str:
    for cues, label in _TOPIC_MAP:
        if any(cue in combined_lower for cue in cues):
            return label
    return ""


def _strip_subject(title_lower: str, pattern: re.Pattern[str]) -> str:
    cleaned = title_lower.strip()
    for _ in range(2):
        updated = pattern.sub("", cleaned).strip(" -—|:·")
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned


def _any_cue(text: str, cues: tuple[str, ...]) -> bool:
    return any(cue in text for cue in cues)


def extract_signals(
    observation: ActivityObservation,
    *,
    use_ocr: bool = True,
) -> ObservationSignals:
    """Extract normalized, privacy-safe contextual signals from ``observation``."""
    process_lower = (observation.process_name or observation.application or "").strip().casefold()
    raw_title = (observation.window_title or "").strip()[:500]
    page_title = (observation.page_title or "").strip()[:300]
    clean_title = _clean_browser_title(page_title or raw_title)
    title_lower = clean_title.casefold()
    ocr_text = (
        observation.ocr_text[:4_000].casefold()
        if use_ocr and not observation.ocr_suppressed_sensitive and observation.ocr_text
        else ""
    )
    explicit_domain = (observation.domain or "").strip().casefold().removeprefix("www.")
    if explicit_domain:
        domain = explicit_domain
    else:
        domain = infer_domain_from_title(clean_title)
        if not domain:
            domain_match = _DOMAIN_RE.search(clean_title)
            domain = domain_match.group(1).casefold() if domain_match else ""
    app_role = _detect_app_role(process_lower, title_lower)
    platform = _detect_platform(title_lower, domain)
    combined = f"{title_lower}\n{ocr_text}" if ocr_text else title_lower
    is_generic = title_lower in _GENERIC_WINDOW_TITLES or len(title_lower) < 3
    return ObservationSignals(
        process_lower=process_lower,
        app_role=app_role,
        clean_title=clean_title,
        title_lower=title_lower,
        platform=platform,
        domain=domain,
        has_ocr=bool(ocr_text.strip()),
        has_meaningful_title=not is_generic,
        topic=_infer_topic(combined),
        is_generic_title=is_generic,
        page_title=page_title or clean_title,
        browser_context_source=(observation.browser_context_source or "").strip(),
    )


def classify_with_context(
    observation: ActivityObservation,
    *,
    use_ocr: bool = True,
) -> ActivityClassification | None:
    """Stage A/B deterministic context-aware classification.

    Returns ``None`` when evidence is ambiguous or insufficient so the caller
    can continue to Stage C (LLM) or Stage D (honest ``Unknown``).
    Never copies raw OCR text into persisted reason/evidence strings.
    """
    signals = extract_signals(observation, use_ocr=use_ocr)
    ocr_lower = (
        observation.ocr_text[:4_000].casefold()
        if use_ocr and not observation.ocr_suppressed_sensitive and observation.ocr_text
        else ""
    )
    combined = f"{signals.title_lower}\n{ocr_lower}" if ocr_lower else signals.title_lower
    source_tag = "window title + OCR" if signals.has_ocr else "window title"
    browser_src = signals.browser_context_source or source_tag
    app_short = observation.application.strip() or (
        "VS Code" if "code.exe" in signals.process_lower else "Desktop App"
    )
    if app_short.casefold() == "code.exe":
        app_short = "VS Code"
    elif app_short.casefold() == "windowsterminal.exe":
        app_short = "Windows Terminal"

    # 0. PAWS AI self-recognition (own dashboard & settings dialogs, never IDEs/browsers)
    if (
        signals.app_role not in {"ide", "browser", "terminal"}
        and "paws ai" in signals.title_lower
        and (
            signals.process_lower in {"pythonw.exe", "python.exe", "paws ai", "paws_ai"}
            or signals.title_lower.startswith("paws ai")
        )
    ):
        return ActivityClassification(
            category=ActivityCategory.ADMINISTRATION,
            confidence=0.84,
            reason="PAWS AI productivity dashboard or settings window detected.",
            evidence=("app:paws_ai", "source:window_title"),
            source=ClassificationSource.RULES,
            secondary_category="productivity_review",
            topic="Productivity Review",
            activity_label="PAWS AI — Productivity dashboard",
        )

    # 1. Explicit video / YouTube disambiguation (NEVER classify YouTube by domain alone)
    if signals.platform == "youtube":
        yt_domain = signals.domain or "youtube.com"
        if _any_cue(combined, _LEARNING_VIDEO_CUES):
            label_topic = signals.topic or "Educational video"
            return ActivityClassification(
                category=ActivityCategory.LEARNING,
                confidence=0.86,
                reason=f"Educational video cues detected via {browser_src}.",
                evidence=(f"domain:{yt_domain}", f"source:{browser_src}", "cues:educational_video"),
                source=ClassificationSource.RULES,
                secondary_category="educational_video",
                learning_mode="passive",
                topic=signals.topic or "Tutorial",
                domain=yt_domain,
                activity_label=f"YouTube — {label_topic}",
            )
        if _any_cue(combined, _JOB_SEARCH_CUES):
            return ActivityClassification(
                category=ActivityCategory.JOB_SEARCH,
                confidence=0.84,
                reason=f"Job search cues detected on YouTube via {browser_src}.",
                evidence=(f"domain:{yt_domain}", f"source:{browser_src}", "cues:job_search"),
                source=ClassificationSource.RULES,
                secondary_category="career_search",
                topic="Career & Internships",
                domain=yt_domain,
                activity_label="YouTube — Job search",
            )
        if _any_cue(combined, _ENTERTAINMENT_CUES):
            is_music = _any_cue(combined, _MUSIC_CUES)
            return ActivityClassification(
                category=ActivityCategory.ENTERTAINMENT,
                confidence=0.85,
                reason=f"Entertainment video cues detected via {browser_src}.",
                evidence=(
                    f"domain:{yt_domain}",
                    f"source:{browser_src}",
                    "cues:music" if is_music else "cues:entertainment",
                ),
                source=ClassificationSource.RULES,
                secondary_category="music" if is_music else "video",
                domain=yt_domain,
                activity_label="YouTube — Music" if is_music else "YouTube — Entertainment",
            )
        yt_subject = _strip_subject(signals.title_lower, _YOUTUBE_STRIP_RE)
        if len(yt_subject) >= 3 and yt_subject not in _GENERIC_WINDOW_TITLES:
            return ActivityClassification(
                category=ActivityCategory.ENTERTAINMENT,
                confidence=0.62,
                reason=(
                    f"YouTube video title detected via {browser_src}; "
                    "eligible for AI refinement."
                ),
                evidence=(f"domain:{yt_domain}", f"source:{browser_src}"),
                source=ClassificationSource.RULES,
                secondary_category="video",
                domain=yt_domain,
                activity_label="YouTube — Video",
            )
        return None  # Bare YouTube or ambiguous title -> Stage C/D or Unknown

    # 1b. Webmail (Gmail / Outlook Web) — NEVER expose email subjects or bodies
    if signals.platform in {"gmail", "outlook_web"}:
        mail_domain = signals.domain or (
            "mail.google.com" if signals.platform == "gmail" else "outlook.live.com"
        )
        mail_name = "Gmail" if signals.platform == "gmail" else "Outlook Web"
        return ActivityClassification(
            category=ActivityCategory.COMMUNICATION,
            confidence=0.88,
            reason="Webmail activity detected (email body capture disabled by default).",
            evidence=(
                f"platform:{signals.platform}",
                f"domain:{mail_domain}",
                "privacy:body_not_captured",
            ),
            source=ClassificationSource.RULES,
            secondary_category="email",
            domain=mail_domain,
            activity_label=f"{mail_name} — Email activity",
        )

    # 2. Streaming platforms with explicit entertainment context
    if signals.platform == "streaming":
        if signals.has_meaningful_title or signals.has_ocr:
            stream_name = _resolve_site_name(signals, "Streaming")
            return ActivityClassification(
                category=ActivityCategory.ENTERTAINMENT,
                confidence=0.84,
                reason=f"Streaming entertainment cues detected via {browser_src}.",
                evidence=(f"platform:{signals.platform}", f"source:{browser_src}"),
                source=ClassificationSource.RULES,
                domain=signals.domain,
                activity_label=f"{stream_name} — Entertainment",
            )
        return None

    # 3. Research papers & academic platforms (arXiv, Google Scholar, Semantic Scholar, portals)
    if signals.platform in {
        "arxiv",
        "google_scholar",
        "semantic_scholar",
        "research_portal",
    } or _any_cue(combined, _RESEARCH_CUES):
        portal_labels = {
            "arxiv": "arXiv",
            "google_scholar": "Google Scholar",
            "semantic_scholar": "Semantic Scholar",
            "research_portal": "Research Portal",
        }
        portal_name = portal_labels.get(signals.platform, "Research")
        return ActivityClassification(
            category=ActivityCategory.RESEARCH,
            confidence=0.88,
            reason=f"Research paper cues detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:research_paper"),
            source=ClassificationSource.RULES,
            secondary_category="reading",
            learning_mode="research",
            topic=signals.topic or "Research Paper",
            domain=signals.domain,
            activity_label=f"{portal_name} — Research",
        )

    # 4. Technical documentation reading (let Google Docs & GitHub use their nuanced rules below)
    if signals.platform not in {"google_docs", "github"} and (
        signals.platform == "documentation" or _any_cue(combined, _DOCS_CUES)
    ):
        doc_name = _resolve_site_name(signals, "Documentation")
        return ActivityClassification(
            category=ActivityCategory.READING,
            confidence=0.83,
            reason=f"Technical documentation cues detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:documentation"),
            source=ClassificationSource.RULES,
            secondary_category="documentation",
            learning_mode="research",
            topic=signals.topic or "Documentation",
            domain=signals.domain,
            activity_label=f"{doc_name} — Reading",
        )

    # 5. Structured online course platforms
    if signals.platform == "course_platform" and (signals.has_meaningful_title or signals.has_ocr):
        course_name = _resolve_site_name(signals, "Online Course")
        return ActivityClassification(
            category=ActivityCategory.LEARNING,
            confidence=0.86,
            reason=f"Online course platform activity detected in {source_tag}.",
            evidence=("platform:course", f"source:{source_tag}"),
            source=ClassificationSource.RULES,
            secondary_category="course",
            learning_mode="passive",
            topic=signals.topic or "Online Course",
            domain=signals.domain,
            activity_label=f"{course_name} — Learning",
        )

    # 6. Job search (check before generic LinkedIn social classification)
    if _any_cue(combined, _JOB_SEARCH_CUES):
        site_name = _resolve_site_name(signals, "")
        return ActivityClassification(
            category=ActivityCategory.JOB_SEARCH,
            confidence=0.84,
            reason=f"Job search cues detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:job_search"),
            source=ClassificationSource.RULES,
            secondary_category="career_search",
            topic="Career & Internships",
            domain=signals.domain,
            activity_label=f"{site_name} — Job search" if site_name else "Job search",
        )

    # 7. AI-assisted learning / debugging / development / research
    if signals.app_role == "ai_assistant" or signals.platform in {
        "chatgpt",
        "claude",
        "gemini",
        "perplexity",
    }:
        ai_default = app_short
        if "chatgpt" in signals.process_lower:
            ai_default = "ChatGPT"
        elif "claude" in signals.process_lower:
            ai_default = "Claude"
        elif "gemini" in signals.process_lower:
            ai_default = "Gemini"
        ai_name = _resolve_site_name(signals, ai_default)
        if _any_cue(combined, _DEBUGGING_CUES):
            return ActivityClassification(
                category=ActivityCategory.DEBUGGING,
                confidence=0.82,
                reason=f"AI-assisted debugging cues detected in {source_tag}.",
                evidence=("role:ai_assistant", f"source:{source_tag}", "cues:debugging"),
                source=ClassificationSource.RULES,
                secondary_category="ai_assisted_development",
                learning_mode="active",
                topic=signals.topic or "Debugging",
                domain=signals.domain,
                activity_label=f"{ai_name} — Debugging",
            )
        if _any_cue(combined, _AI_LEARNING_CUES):
            return ActivityClassification(
                category=ActivityCategory.LEARNING,
                confidence=0.82,
                reason=f"AI-assisted learning discussion cues detected in {source_tag}.",
                evidence=("role:ai_assistant", f"source:{source_tag}", "cues:learning"),
                source=ClassificationSource.RULES,
                secondary_category="ai_assisted_learning",
                learning_mode="active",
                topic=signals.topic or "AI-Assisted Learning",
                domain=signals.domain,
                activity_label=f"{ai_name} — Learning",
            )
        if _any_cue(combined, _WRITING_CUES):
            return ActivityClassification(
                category=ActivityCategory.WRITING,
                confidence=0.80,
                reason=f"AI-assisted writing cues detected in {source_tag}.",
                evidence=("role:ai_assistant", f"source:{source_tag}", "cues:writing"),
                source=ClassificationSource.RULES,
                secondary_category="ai_assisted_writing",
                learning_mode="active",
                topic=signals.topic or "Writing",
                domain=signals.domain,
                activity_label=f"{ai_name} — Writing",
            )
        if _any_cue(combined, _DATA_ANALYSIS_CUES):
            return ActivityClassification(
                category=ActivityCategory.DATA_ANALYSIS,
                confidence=0.80,
                reason=f"AI-assisted data analysis cues detected in {source_tag}.",
                evidence=("role:ai_assistant", f"source:{source_tag}", "cues:data_analysis"),
                source=ClassificationSource.RULES,
                secondary_category="ai_assisted_analysis",
                learning_mode="active",
                topic=signals.topic or "Data Analysis",
                domain=signals.domain,
                activity_label=f"{ai_name} — Data analysis",
            )
        ai_subject = _strip_subject(signals.title_lower, _AI_STRIP_RE)
        if len(ai_subject) >= 3 and ai_subject not in _GENERIC_WINDOW_TITLES:
            return ActivityClassification(
                category=ActivityCategory.RESEARCH,
                confidence=0.68,
                reason=(
                    f"AI assistant conversation detected via {browser_src}; "
                    "eligible for AI refinement."
                ),
                evidence=("role:ai_assistant", f"source:{browser_src}"),
                source=ClassificationSource.RULES,
                secondary_category="ai_assisted_research",
                learning_mode="active",
                topic=signals.topic or "AI Research",
                domain=signals.domain,
                activity_label=f"{ai_name} — AI research",
            )
        return None  # Bare ChatGPT / generic title -> Stage C or Unknown

    # 8. Meetings
    if signals.app_role == "meeting" or _any_cue(combined, _MEETING_CUES):
        return ActivityClassification(
            category=ActivityCategory.MEETINGS,
            confidence=0.85,
            reason=f"Meeting context detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:meeting"),
            source=ClassificationSource.RULES,
        )

    # 9. Terminals & shells (NEVER classify bare terminal as coding/unknown blindly)
    if signals.app_role == "terminal":
        if _any_cue(combined, _DEBUGGING_CUES):
            return ActivityClassification(
                category=ActivityCategory.DEBUGGING,
                confidence=0.85,
                reason=f"Terminal test/error debugging cues detected in {source_tag}.",
                evidence=("role:terminal", f"source:{source_tag}", "cues:debugging"),
                source=ClassificationSource.RULES,
                secondary_category="development",
                learning_mode="active",
                topic=signals.topic or "Testing & Debugging",
                activity_label=f"{app_short} — Debugging",
            )
        if _any_cue(combined, _TERMINAL_CODING_CUES) or _CODE_FILE_RE.search(combined):
            return ActivityClassification(
                category=ActivityCategory.CODING,
                confidence=0.82,
                reason=f"Terminal development command cues detected in {source_tag}.",
                evidence=("role:terminal", f"source:{source_tag}", "cues:development"),
                source=ClassificationSource.RULES,
                secondary_category="terminal_development",
                learning_mode="applied",
                topic=signals.topic or "Project Development",
                activity_label=f"{app_short} — Development",
            )
        return None  # Bare PowerShell/CMD with no content -> Stage C or Unknown

    # 10. IDEs / code editors (require file, code, or workspace title context!)
    if signals.app_role == "ide":
        if _any_cue(combined, _DEBUGGING_CUES):
            return ActivityClassification(
                category=ActivityCategory.DEBUGGING,
                confidence=0.85,
                reason=f"IDE debugging/test cues detected in {source_tag}.",
                evidence=("role:ide", f"source:{source_tag}", "cues:debugging"),
                source=ClassificationSource.RULES,
                secondary_category="development",
                learning_mode="active",
                topic=signals.topic or "Testing & Debugging",
                activity_label=f"{app_short} — Debugging",
            )
        if _DATA_FILE_RE.search(combined) or _any_cue(combined, _DATA_ANALYSIS_CUES):
            return ActivityClassification(
                category=ActivityCategory.DATA_ANALYSIS,
                confidence=0.84,
                reason=f"Data analysis notebook/library cues detected in {source_tag}.",
                evidence=("role:ide", f"source:{source_tag}", "cues:data_analysis"),
                source=ClassificationSource.RULES,
                learning_mode="applied",
                topic=signals.topic or "Data Analysis",
                activity_label=f"{app_short} — Data analysis",
            )
        if _DOC_FILE_RE.search(signals.title_lower) and not _CODE_FILE_RE.search(
            signals.title_lower
        ):
            return ActivityClassification(
                category=ActivityCategory.WRITING,
                confidence=0.82,
                reason=f"Document/Markdown editing detected in {source_tag}.",
                evidence=("role:ide", f"source:{source_tag}", "cues:document_file"),
                source=ClassificationSource.RULES,
                learning_mode="applied",
                topic=signals.topic or "Technical Writing",
                activity_label=f"{app_short} — Technical writing",
            )
        if _CODE_FILE_RE.search(combined) or any(
            tok in combined for tok in ("def ", "class ", "import ", "function ", "return ")
        ):
            impl_topic = f"{signals.topic} implementation" if signals.topic else "Implementation"
            return ActivityClassification(
                category=ActivityCategory.CODING,
                confidence=0.88,
                reason=f"Source code editing context detected in {source_tag}.",
                evidence=("role:ide", f"source:{source_tag}", "cues:source_code"),
                source=ClassificationSource.RULES,
                learning_mode="applied",
                topic=signals.topic or "Software Development",
                activity_label=f"{app_short} — {impl_topic}",
            )
        # Workspace title like "PAWS AI - Antigravity IDE" (not bare app splash screen)
        if signals.has_meaningful_title and " - " in signals.clean_title:
            return ActivityClassification(
                category=ActivityCategory.CODING,
                confidence=0.76,
                reason="Active IDE project workspace title detected.",
                evidence=("role:ide", "source:workspace_title"),
                source=ClassificationSource.RULES,
                secondary_category="workspace",
                learning_mode="applied",
                topic=signals.topic or "Software Development",
                activity_label=f"{app_short} — Project workspace",
            )
        return None  # Bare IDE splash -> Unknown

    # 11. Design apps/platforms
    if (signals.app_role == "design" or signals.platform == "figma") and (
        signals.has_meaningful_title or _any_cue(combined, _DESIGN_CUES)
    ):
        design_name = _resolve_site_name(signals, app_short)
        return ActivityClassification(
            category=ActivityCategory.DESIGN,
            confidence=0.82,
            reason=f"Design workspace cues detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:design"),
            source=ClassificationSource.RULES,
            topic=signals.topic or "UI / UX Design",
            domain=signals.domain,
            activity_label=f"{design_name} — Design",
        )

    # 12. Data analysis apps
    if signals.app_role == "data" and _any_cue(combined, _DATA_ANALYSIS_CUES):
        return ActivityClassification(
            category=ActivityCategory.DATA_ANALYSIS,
            confidence=0.82,
            reason=f"Data analysis cues detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:data_analysis"),
            source=ClassificationSource.RULES,
            learning_mode="applied",
            topic=signals.topic or "Data Analysis",
        )

    # 13. Writing / notes apps & Google Docs (distinguish writing vs reading docs)
    if signals.platform == "google_docs":
        docs_domain = signals.domain or "docs.google.com"
        if not signals.has_meaningful_title and not signals.has_ocr:
            return None
        if _any_cue(combined, _DOCS_READING_CUES):
            return ActivityClassification(
                category=ActivityCategory.READING,
                confidence=0.82,
                reason=f"Documentation reading cues detected via {browser_src}.",
                evidence=("platform:google_docs", f"domain:{docs_domain}", f"source:{browser_src}"),
                source=ClassificationSource.RULES,
                secondary_category="documentation",
                learning_mode="research",
                topic=signals.topic or "Documentation",
                domain=docs_domain,
                activity_label="Google Docs — Reading documentation",
            )
        return ActivityClassification(
            category=ActivityCategory.WRITING,
            confidence=0.83,
            reason=f"Document editing context detected via {browser_src}.",
            evidence=("platform:google_docs", f"domain:{docs_domain}", f"source:{browser_src}"),
            source=ClassificationSource.RULES,
            secondary_category="document",
            learning_mode="active",
            topic=signals.topic or "Writing & Notes",
            domain=docs_domain,
            activity_label="Google Docs — Writing document",
        )

    if signals.app_role == "writing" and (
        signals.has_meaningful_title or _any_cue(combined, _WRITING_CUES)
    ):
        return ActivityClassification(
            category=ActivityCategory.WRITING,
            confidence=0.80,
            reason=f"Writing/note-taking cues detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:writing"),
            source=ClassificationSource.RULES,
            learning_mode="active",
            topic=signals.topic or "Writing & Notes",
            activity_label=f"{app_short} — Writing & notes",
        )

    # 14. GitHub / Stack Overflow in browser (nuanced GitHub activity!)
    if signals.platform == "github":
        gh_domain = signals.domain or "github.com"
        if not signals.has_meaningful_title and not signals.has_ocr:
            return None
        if _any_cue(combined, _GITHUB_ISSUE_CUES):
            return ActivityClassification(
                category=ActivityCategory.ADMINISTRATION,
                confidence=0.82,
                reason=f"GitHub issue/project management cues detected via {browser_src}.",
                evidence=("platform:github", f"domain:{gh_domain}", "cues:issues"),
                source=ClassificationSource.RULES,
                secondary_category="development",
                topic=signals.topic or "Project Management",
                domain=gh_domain,
                activity_label="GitHub — Managing issues",
            )
        if _any_cue(combined, _GITHUB_DOCS_CUES):
            return ActivityClassification(
                category=ActivityCategory.RESEARCH,
                confidence=0.82,
                reason=f"GitHub documentation reading cues detected via {browser_src}.",
                evidence=("platform:github", f"domain:{gh_domain}", "cues:documentation"),
                source=ClassificationSource.RULES,
                secondary_category="documentation",
                learning_mode="research",
                topic=signals.topic or "Documentation",
                domain=gh_domain,
                activity_label="GitHub — Project documentation",
            )
        is_review = _any_cue(combined, _GITHUB_REVIEW_CUES)
        return ActivityClassification(
            category=ActivityCategory.CODING,
            confidence=0.83,
            reason=f"GitHub code/repository activity detected via {browser_src}.",
            evidence=("platform:github", f"domain:{gh_domain}", f"source:{browser_src}"),
            source=ClassificationSource.RULES,
            secondary_category="development",
            learning_mode="applied",
            topic=signals.topic or "Software Engineering",
            domain=gh_domain,
            activity_label="GitHub — Code review" if is_review else "GitHub — Project repository",
        )
    if signals.platform == "stackoverflow" and (signals.has_meaningful_title or signals.has_ocr):
        return ActivityClassification(
            category=ActivityCategory.DEBUGGING,
            confidence=0.80,
            reason=f"Technical Q&A debugging cues detected via {browser_src}.",
            evidence=("platform:stackoverflow", f"source:{browser_src}"),
            source=ClassificationSource.RULES,
            secondary_category="research",
            learning_mode="research",
            topic=signals.topic or "Troubleshooting",
            domain=signals.domain or "stackoverflow.com",
            activity_label="Stack Overflow — Troubleshooting",
        )

    # 15. Social media (only when platform + title/content indicates feed browsing)
    if signals.platform in {"social", "linkedin", "reddit"}:
        if signals.platform == "reddit" and _any_cue(combined, _LEARNING_VIDEO_CUES):
            return ActivityClassification(
                category=ActivityCategory.RESEARCH,
                confidence=0.74,
                reason=f"Technical forum reading cues detected in {source_tag}.",
                evidence=("platform:reddit", f"source:{source_tag}", "cues:technical"),
                source=ClassificationSource.RULES,
                learning_mode="research",
                topic=signals.topic,
                domain=signals.domain or "reddit.com",
                activity_label="Reddit — Technical reading",
            )
        if signals.has_meaningful_title or signals.has_ocr:
            site_name = _resolve_site_name(signals, "Social Media")
            social_domain = signals.domain or infer_domain_from_title(signals.clean_title)
            return ActivityClassification(
                category=ActivityCategory.SOCIAL_MEDIA,
                confidence=0.78,
                reason=f"{site_name} activity detected in {source_tag}.",
                evidence=(f"platform:{signals.platform}", f"source:{source_tag}"),
                source=ClassificationSource.RULES,
                domain=social_domain,
                activity_label=f"{site_name} — Social media",
            )
        return None

    # 16. Communication apps (require meaningful title or chat OCR)
    if signals.app_role == "communication" and (signals.has_meaningful_title or signals.has_ocr):
        return ActivityClassification(
            category=ActivityCategory.COMMUNICATION,
            confidence=0.78,
            reason=f"Communication application context detected in {source_tag}.",
            evidence=("role:communication", f"source:{source_tag}"),
            source=ClassificationSource.RULES,
        )

    # 17. File manager / system administration
    if signals.app_role in {"file_manager", "system"} and signals.has_meaningful_title:
        return ActivityClassification(
            category=ActivityCategory.ADMINISTRATION,
            confidence=0.76,
            reason="System or file management window detected.",
            evidence=(f"role:{signals.app_role}", "source:window_title"),
            source=ClassificationSource.RULES,
        )

    # 18. Wikipedia reading
    if signals.platform == "wikipedia" and signals.has_meaningful_title:
        return ActivityClassification(
            category=ActivityCategory.READING,
            confidence=0.78,
            reason="Encyclopedia reading context detected in window title.",
            evidence=("platform:wikipedia", "source:window_title"),
            source=ClassificationSource.RULES,
            learning_mode="research",
            topic=signals.topic or "Reading",
            domain=signals.domain or "wikipedia.org",
            activity_label="Wikipedia — Reading",
        )

    # 18b. Planning & project management tools
    if any(d in signals.domain for d in _PLANNING_DOMAINS) and (
        signals.has_meaningful_title or signals.has_ocr
    ):
        site_name = _resolve_site_name(signals, "Planning")
        return ActivityClassification(
            category=ActivityCategory.ADMINISTRATION,
            confidence=0.80,
            reason=f"Planning and project management tool detected via {browser_src}.",
            evidence=(f"domain:{signals.domain}", f"source:{browser_src}"),
            source=ClassificationSource.RULES,
            secondary_category="planning",
            topic=signals.topic or "Planning & Tasks",
            domain=signals.domain,
            activity_label=f"{site_name} — Planning & tasks",
        )

    # 18c. Spreadsheets & presentations
    if (
        "sheets.google.com" in signals.domain or signals.process_lower == "excel.exe"
    ) and signals.has_meaningful_title:
        name = _resolve_site_name(signals, app_short)
        return ActivityClassification(
            category=ActivityCategory.DATA_ANALYSIS,
            confidence=0.78,
            reason=f"Spreadsheet activity detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:spreadsheet"),
            source=ClassificationSource.RULES,
            secondary_category="spreadsheet",
            topic=signals.topic or "Spreadsheets",
            domain=signals.domain,
            activity_label=f"{name} — Spreadsheets",
        )
    if (
        "slides.google.com" in signals.domain or signals.process_lower == "powerpnt.exe"
    ) and signals.has_meaningful_title:
        name = _resolve_site_name(signals, app_short)
        return ActivityClassification(
            category=ActivityCategory.WRITING,
            confidence=0.78,
            reason=f"Presentation editing detected in {source_tag}.",
            evidence=(f"source:{source_tag}", "cues:presentation"),
            source=ClassificationSource.RULES,
            secondary_category="presentation",
            topic=signals.topic or "Presentation",
            domain=signals.domain,
            activity_label=f"{name} — Presentation",
        )

    # 18d. Maps & navigation
    if (
        signals.domain in {"maps.google.com", "openstreetmap.org"}
        or _any_cue(combined, _MAPS_CUES)
    ):
        site_name = _resolve_site_name(signals, "Maps")
        return ActivityClassification(
            category=ActivityCategory.BROWSING,
            confidence=0.78,
            reason=f"Maps and navigation context detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:navigation"),
            source=ClassificationSource.RULES,
            secondary_category="navigation",
            topic="Navigation",
            domain=signals.domain,
            activity_label=f"{site_name} — Navigation",
        )

    # 18e. Startup / market / company research
    if _any_cue(combined, _MARKET_RESEARCH_CUES):
        site_name = _resolve_site_name(signals, "Web")
        return ActivityClassification(
            category=ActivityCategory.RESEARCH,
            confidence=0.76,
            reason=f"Market and startup research cues detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:market_research"),
            source=ClassificationSource.RULES,
            secondary_category="market_research",
            topic=signals.topic or "Market Research",
            domain=signals.domain,
            activity_label=f"{site_name} — Market research",
        )

    # 18f. Housing / property / rental search
    if _any_cue(combined, _PROPERTY_SEARCH_CUES):
        site_name = _resolve_site_name(signals, "Web")
        return ActivityClassification(
            category=ActivityCategory.BROWSING,
            confidence=0.76,
            reason=f"Property and rental search cues detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:property_search"),
            source=ClassificationSource.RULES,
            secondary_category="property_search",
            topic="Property Search",
            domain=signals.domain,
            activity_label=f"{site_name} — Property search",
        )

    # 18g. Food delivery & e-commerce / shopping
    if _any_cue(combined, _SHOPPING_CUES):
        site_name = _resolve_site_name(signals, "Web")
        return ActivityClassification(
            category=ActivityCategory.BROWSING,
            confidence=0.76,
            reason=f"Shopping or food delivery cues detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:shopping"),
            source=ClassificationSource.RULES,
            secondary_category="shopping",
            topic="Shopping & Delivery",
            domain=signals.domain,
            activity_label=f"{site_name} — Shopping & delivery",
        )

    # 18h. Tech blogs, newsletters, and articles
    if (
        any(d in signals.domain for d in _BLOG_READING_DOMAINS)
        or _any_cue(combined, _BLOG_READING_CUES)
    ) and signals.has_meaningful_title:
        site_name = _resolve_site_name(signals, "Web")
        return ActivityClassification(
            category=ActivityCategory.READING,
            confidence=0.76,
            reason=f"Article or blog reading cues detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:reading"),
            source=ClassificationSource.RULES,
            secondary_category="article",
            learning_mode="research",
            topic=signals.topic or "Reading",
            domain=signals.domain,
            activity_label=f"{site_name} — Reading",
        )

    # 18i. Web search engines
    if (
        " - google search" in signals.title_lower
        or "bing" in signals.domain
        or "duckduckgo" in signals.domain
        or "duckduckgo" in signals.title_lower
    ) and signals.has_meaningful_title:
        site_name = _resolve_site_name(signals, "Google")
        return ActivityClassification(
            category=ActivityCategory.RESEARCH,
            confidence=0.74,
            reason=f"Web search activity detected via {browser_src}.",
            evidence=(f"source:{browser_src}", "cues:web_search"),
            source=ClassificationSource.RULES,
            secondary_category="web_search",
            topic=signals.topic or "Web Research",
            domain=signals.domain,
            activity_label=f"{site_name} — Web research",
        )

    # 18j. Desktop media players
    if signals.process_lower in _MEDIA_PLAYER_APPS and signals.has_meaningful_title:
        return ActivityClassification(
            category=ActivityCategory.ENTERTAINMENT,
            confidence=0.80,
            reason="Desktop media playback detected from window title.",
            evidence=("role:media_player", "source:window_title"),
            source=ClassificationSource.RULES,
            secondary_category="media",
            activity_label=f"{app_short} — Media",
        )

    # 18k. Desktop PDF / document viewers (and browser PDF tabs)
    if (
        signals.process_lower in _PDF_VIEWER_APPS
        or (signals.app_role == "browser" and ".pdf" in signals.title_lower)
    ) and signals.has_meaningful_title:
        return ActivityClassification(
            category=ActivityCategory.READING,
            confidence=0.80,
            reason="PDF or document reading context detected.",
            evidence=("cues:pdf_document", f"source:{source_tag}"),
            source=ClassificationSource.RULES,
            secondary_category="document",
            learning_mode="research",
            topic=signals.topic or "Document Reading",
            domain=signals.domain,
            activity_label=f"{app_short} — Document reading",
        )

    # 18l. Desktop note/text editors
    if signals.process_lower in _NOTE_EDITOR_APPS and signals.has_meaningful_title:
        return ActivityClassification(
            category=ActivityCategory.WRITING,
            confidence=0.76,
            reason="Desktop text or note editing detected.",
            evidence=("role:text_editor", "source:window_title"),
            source=ClassificationSource.RULES,
            secondary_category="notes",
            topic=signals.topic or "Notes",
            activity_label=f"{app_short} — Notes",
        )

    # 19. General identifiable web browsing (below default 0.70 threshold so LLM can refine)
    if signals.app_role == "browser" and signals.has_meaningful_title:
        site_name = _resolve_site_name(signals, "")
        if site_name:
            browse_label = f"{site_name} — Browsing"
        elif signals.topic:
            browse_label = f"{signals.topic} — Web browsing"
        else:
            browse_label = "Web — Browsing"
        return ActivityClassification(
            category=ActivityCategory.BROWSING,
            confidence=0.62,
            reason="Identifiable web page without strong topic cues; eligible for AI refinement.",
            evidence=("role:browser", f"source:{browser_src}"),
            source=ClassificationSource.RULES,
            topic=signals.topic,
            domain=signals.domain,
            activity_label=browse_label,
        )

    return None
