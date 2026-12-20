"""Hierarchical 4-stage context-aware activity classifier.

Stage A: Fast deterministic classification for idle & unambiguous signals.
Stage B: Context-aware disambiguation (browser/title/AI-assistant/terminal/IDE)
         plus recent-context continuity within 180 seconds.
Stage C: Evidence-grounded LLM classification (local or consented cloud).
Stage D: Honest ``Unknown`` when evidence is genuinely insufficient.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from paws_ai.core.taxonomy import LEARNING_MODES, category_label, parse_model_category
from paws_ai.intelligence.classification.context import classify_with_context
from paws_ai.intelligence.models import (
    ActivityCategory,
    ActivityClassification,
    ClassificationSource,
    ClassifiedObservation,
)
from paws_ai.monitoring.browser.models import (
    clean_browser_window_title,
    infer_domain_from_title,
    site_display_name,
)
from paws_ai.monitoring.capture.app_identity import resolve_application_identity
from paws_ai.monitoring.models import ActivityObservation

MAX_OCR_CHARS = 4_000
_MODEL_EVIDENCE_FIELDS = frozenset({"application", "domain", "window_title", "ocr_text"})
_CONTENT_EVIDENCE_FIELDS = frozenset({"window_title", "ocr_text"})
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_STRICT_KEYS = frozenset({"activity", "confidence", "evidence_fields"})
_OPTIONAL_KEYS = frozenset({"secondary_category", "learning_mode", "topic", "reason"})


def strip_thinking_blocks(text: str) -> str:
    """Remove ``<think>...</think>`` reasoning blocks emitted by reasoning models."""
    return _THINK_BLOCK_RE.sub("", text).strip()


@dataclass(frozen=True)
class ActivityRule:
    category: ActivityCategory
    context_terms: tuple[str, ...]
    application_terms: tuple[str, ...] = ()
    confidence: float = 0.82
    minimum_context_matches: int = 1
    require_application_match: bool = False

    def __post_init__(self) -> None:
        if not self.context_terms or not 1 <= self.minimum_context_matches <= len(
            self.context_terms
        ):
            raise ValueError("Activity rules require contextual evidence.")
        if not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Rule confidence must be between zero and one.")


@dataclass(frozen=True)
class ActivityRuleConfig:
    rules: tuple[ActivityRule, ...] = (
        ActivityRule(
            ActivityCategory.DATA_SCIENCE,
            (
                "pandas",
                "numpy",
                "dataframe",
                "dataset",
                "regression model",
                "model training",
                "scatter plot",
            ),
            ("jupyter", "rstudio", "spyder", "notebook"),
            0.84,
        ),
        ActivityRule(
            ActivityCategory.DEBUGGING,
            (
                "pytest",
                "traceback",
                "assertionerror",
                "typeerror",
                "valueerror",
                "stack trace",
                "breakpoint",
            ),
            ("code.exe", "antigravity ide", "pycharm", "terminal", "powershell"),
            0.85,
        ),
        ActivityRule(
            ActivityCategory.CODING,
            (
                ".py",
                ".ts",
                ".tsx",
                ".js",
                ".java",
                ".go",
                ".rs",
                "def ",
                "class ",
                "import ",
                "git status",
                "npm test",
                "function ",
                "console.log",
            ),
            (
                "code.exe",
                "antigravity ide",
                "visual studio code",
                "pycharm",
                "intellij",
                "cursor",
                "devenv",
                "terminal",
                "vim",
            ),
            0.84,
        ),
        ActivityRule(
            ActivityCategory.JOB_SEARCH,
            (
                "job opening",
                "job search",
                "linkedin jobs",
                "indeed jobs",
                "greenhouse",
                "career opportunities",
                "resume builder",
                "application status",
                "interview scheduled",
                "apply for",
            ),
            confidence=0.84,
        ),
        ActivityRule(
            ActivityCategory.LEARNING,
            (
                "tutorial",
                "lesson",
                "course",
                "lecture",
                "training module",
                "learn how to",
                "educational video",
                "documentation",
            ),
            confidence=0.8,
        ),
        ActivityRule(
            ActivityCategory.RESEARCH,
            (
                "arxiv",
                "doi:",
                "abstract",
                "preprint",
                "journal article",
                "conference paper",
                "bibliography",
                "citation",
                "research paper",
                "machine learning",
                "neural network",
                "algorithm",
                "methodology",
            ),
            confidence=0.82,
            minimum_context_matches=2,
        ),
        ActivityRule(
            ActivityCategory.COMMUNICATION,
            (
                "chat",
                "messages",
                "inbox",
                "direct message",
                "channel",
                "email",
            ),
            ("slack", "teams", "outlook", "discord", "mail"),
            0.8,
            require_application_match=True,
        ),
        ActivityRule(
            ActivityCategory.MEETINGS,
            (
                "google meet",
                "zoom meeting",
                "teams meeting",
                "huddle",
                "standup",
            ),
            confidence=0.84,
        ),
        ActivityRule(
            ActivityCategory.ENTERTAINMENT,
            (
                "movie",
                "episode",
                "gameplay",
                "music video",
                "comedy special",
                "twitch stream",
                "live stream",
                "soundtrack",
            ),
            ("netflix", "twitch", "spotify", "youtube"),
            0.8,
        ),
        ActivityRule(
            ActivityCategory.ADMINISTRATION,
            (
                "calendar event",
                "invoice",
                "expense report",
                "settings page",
                "file explorer",
                "folder properties",
                "spreadsheet",
            ),
            confidence=0.76,
        ),
        ActivityRule(
            ActivityCategory.OTHER,
            (
                "software update",
                "system update",
                "printer setup",
                "device manager",
                "file transfer",
            ),
            confidence=0.74,
        ),
    )


class InvalidClassification(ValueError):
    """Raised when a model result is malformed or unsupported by its evidence."""


class ActivityClassifier:
    """Rule-first, context-aware classifier accepting only evidence-grounded output."""

    def __init__(self, rules: ActivityRuleConfig | None = None) -> None:
        self._rules = rules or ActivityRuleConfig()

    def classify_rules(
        self,
        observation: ActivityObservation,
        previous: ClassifiedObservation | None = None,
        *,
        use_ocr: bool = True,
    ) -> ActivityClassification:
        # Stage A: Idle state is its own explicit category (never Unknown).
        if observation.is_idle:
            return ActivityClassification(
                ActivityCategory.IDLE,
                1.0,
                "No recent keyboard or mouse input detected.",
                ("signal:idle",),
                ClassificationSource.RULES,
            )

        # Stage B1: Privacy-safe context-aware disambiguation (platform/title/role/OCR).
        contextual = classify_with_context(observation, use_ocr=use_ocr)
        if contextual is not None and contextual.confidence >= 0.75:
            return contextual

        # Stage A/B2: Configured keyword rules (for custom ActivityRuleConfig or broad OCR).
        context_fields = [observation.window_title[:500]]
        if use_ocr and not observation.ocr_suppressed_sensitive and observation.ocr_text:
            context_fields.append(observation.ocr_text[:MAX_OCR_CHARS])
        context = "\n".join(context_fields).casefold()
        application = observation.application[:200].casefold()
        matches: list[tuple[ActivityRule, tuple[str, ...], bool]] = []

        for rule in self._rules.rules:
            matched_terms = tuple(term for term in rule.context_terms if term.casefold() in context)
            if len(matched_terms) < rule.minimum_context_matches or (
                rule.require_application_match
                and not any(term.casefold() in application for term in rule.application_terms)
            ):
                continue
            application_match = any(
                term.casefold() in application for term in rule.application_terms
            )
            evidence = self._matching_evidence(
                rule.context_terms,
                context_fields,
            )
            if application_match:
                evidence = (*evidence, observation.application)
            matches.append((rule, evidence, application_match))

        if matches:
            rule, evidence, application_match = max(
                matches,
                key=lambda match: (
                    match[0].confidence + (0.04 if match[2] else 0.0),
                    len(match[1]),
                ),
            )
            confidence = min(
                0.95,
                rule.confidence + (0.04 if application_match else 0.0),
            )
            return ActivityClassification(
                rule.category,
                confidence,
                "Classification matched configured activity context.",
                tuple(dict.fromkeys(item for item in evidence if item)),
                ClassificationSource.RULES,
            )

        # Stage B3: Recent context continuity (same app + title within 180s, or unchanged screen).
        if previous is not None and self._same_recent_context(observation, previous):
            prior = previous.classification
            if prior.category not in (ActivityCategory.UNKNOWN, ActivityCategory.IDLE):
                evidence = tuple(
                    item
                    for item in (
                        observation.application,
                        observation.window_title,
                    )
                    if item
                )
                return ActivityClassification(
                    prior.category,
                    min(0.76, prior.confidence * 0.92),
                    "Continued recent foreground context with unchanged activity.",
                    evidence,
                    ClassificationSource.CONTEXT,
                    secondary_category=prior.secondary_category,
                    learning_mode=prior.learning_mode,
                    topic=prior.topic,
                    domain=observation.domain or prior.domain,
                    activity_label=prior.activity_label,
                )

        # Return lower-confidence contextual hint (e.g., general browsing 0.62) so Stage C refines.
        if contextual is not None:
            return contextual

        # Stage D: Honest unknown when evidence is genuinely insufficient.
        return ActivityClassification(
            ActivityCategory.UNKNOWN,
            0.0,
            "Available context does not support a specific activity category.",
        )

    @staticmethod
    def model_input(
        observation: ActivityObservation,
        previous: ClassifiedObservation | None = None,
        *,
        use_ocr: bool = True,
    ) -> dict[str, object]:
        return {
            "application": observation.application[:200],
            "domain": observation.domain[:200],
            "window_title": observation.window_title[:500],
            "ocr_text": (
                observation.ocr_text[:MAX_OCR_CHARS]
                if use_ocr and not observation.ocr_suppressed_sensitive and observation.ocr_text
                else ""
            ),
            "timestamp": observation.observed_at.isoformat(),
            "previous_activity": (
                previous.classification.category.value if previous is not None else ""
            ),
        }

    @staticmethod
    def prompt_for_model(structured_input: Mapping[str, object]) -> str:
        observation = {
            field: structured_input.get(field, "")
            for field in ("application", "window_title", "ocr_text")
        }
        domain_val = str(structured_input.get("domain", "") or "").strip()
        if domain_val:
            observation["domain"] = domain_val[:200]
        categories = ", ".join(category.value for category in ActivityCategory)
        return (
            "Classify the desktop activity using only this observation JSON. "
            "Never classify solely by executable name or bare domain — always use "
            "window_title and ocr_text context (e.g. YouTube tutorial -> learning, "
            "YouTube movie clip -> entertainment, terminal pytest -> debugging). "
            "Return only one JSON object with required keys: activity, confidence, "
            "evidence_fields. Optional keys: secondary_category, learning_mode "
            "(passive, active, applied, research, or empty), topic, reason. "
            f"activity must be one of {categories}; confidence must be a number from 0 to 1; "
            "evidence_fields must list one to three supplied field names whose "
            "values support the classification. Allowed names are application, domain, "
            "window_title, and ocr_text. Do not quote raw OCR or invent evidence. "
            "A specific activity requires window_title or ocr_text evidence; "
            "application or domain alone is never sufficient. If the fields are empty or "
            "unclear, return activity unknown and an empty evidence_fields list. "
            'Example output: {"activity":"learning","confidence":0.85,'
            '"evidence_fields":["window_title"],"secondary_category":"educational_video",'
            '"learning_mode":"passive","topic":"Python","reason":"Educational tutorial video."}\n'
            "Observation:\n" + json.dumps(observation, ensure_ascii=True, separators=(",", ":"))
        )

    @staticmethod
    def from_model_response(
        response: Mapping[str, object],
        observation: ActivityObservation,
        *,
        confidence_threshold: float,
        use_ocr: bool = True,
        source: ClassificationSource = ClassificationSource.LOCAL_MODEL,
    ) -> ActivityClassification:
        keys = set(response)
        if not _STRICT_KEYS.issubset(keys):
            raise InvalidClassification(
                "Model response must contain activity, confidence, and evidence_fields."
            )
        unexpected = keys - _STRICT_KEYS - _OPTIONAL_KEYS
        if unexpected:
            raise InvalidClassification(
                "Model response must contain only supported classification keys."
            )

        raw_category = response.get("activity")
        if not isinstance(raw_category, str):
            raise InvalidClassification("Model activity must be a string.")
        try:
            category = parse_model_category(raw_category)
        except ValueError as error:
            raise InvalidClassification("Model returned an unsupported activity.") from error

        raw_confidence = response.get("confidence")
        if isinstance(raw_confidence, bool) or not isinstance(raw_confidence, (int, float)):
            raise InvalidClassification("Model confidence must be a finite value from 0 to 1.")
        try:
            confidence = float(raw_confidence)
        except (OverflowError, TypeError, ValueError) as error:
            raise InvalidClassification(
                "Model confidence must be a finite value from 0 to 1."
            ) from error
        if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise InvalidClassification("Model confidence must be a finite value from 0 to 1.")

        raw_evidence = response.get("evidence_fields")
        if (
            not isinstance(raw_evidence, list)
            or len(raw_evidence) > 3
            or any(not isinstance(item, str) for item in raw_evidence)
            or len(set(raw_evidence)) != len(raw_evidence)
        ):
            raise InvalidClassification(
                "Model evidence_fields must contain up to three unique field names."
            )

        available_fields = {
            "application": observation.application[:200],
            "domain": observation.domain[:200],
            "window_title": observation.window_title[:500],
            "ocr_text": (
                observation.ocr_text[:MAX_OCR_CHARS]
                if use_ocr and not observation.ocr_suppressed_sensitive and observation.ocr_text
                else ""
            ),
        }
        evidence_fields = tuple(raw_evidence)
        for field in evidence_fields:
            if field not in _MODEL_EVIDENCE_FIELDS:
                raise InvalidClassification(
                    "Model evidence_fields must reference supplied observation fields."
                )
            if not available_fields[field].strip():
                raise InvalidClassification(
                    "Model evidence_fields references a missing or empty field."
                )

        if category is not ActivityCategory.UNKNOWN and not any(
            field in _CONTENT_EVIDENCE_FIELDS for field in evidence_fields
        ):
            raise InvalidClassification(
                "A specific activity requires window_title or ocr_text evidence."
            )

        raw_secondary = response.get("secondary_category", "")
        secondary_category = (
            raw_secondary.strip().lower()[:64] if isinstance(raw_secondary, str) else ""
        )
        raw_learning_mode = response.get("learning_mode", "")
        learning_mode = (
            raw_learning_mode.strip().lower()
            if isinstance(raw_learning_mode, str)
            and raw_learning_mode.strip().lower() in LEARNING_MODES
            else ""
        )
        raw_topic = response.get("topic", "")
        topic = " ".join(raw_topic.split())[:80] if isinstance(raw_topic, str) else ""
        raw_reason = response.get("reason", "")
        model_reason = " ".join(raw_reason.split())[:200] if isinstance(raw_reason, str) else ""

        if confidence < confidence_threshold:
            category = ActivityCategory.UNKNOWN
            secondary_category = ""
            learning_mode = ""

        resolved_domain = observation.domain.strip().casefold() or infer_domain_from_title(
            clean_browser_window_title(observation.page_title or observation.window_title)
        )
        activity_label = ""
        if category is not ActivityCategory.UNKNOWN:
            subject = site_display_name(resolved_domain) if resolved_domain else ""
            if not subject:
                raw_app = observation.application.strip()
                if not raw_app or raw_app.casefold().endswith(".exe"):
                    subject = resolve_application_identity(
                        observation.process_name or raw_app,
                        window_title=observation.window_title,
                    )
                else:
                    subject = raw_app
            detail = topic or category_label(category.value)
            activity_label = f"{subject} — {detail}"[:160] if subject else detail[:160]

        provider_label = "cloud" if source is ClassificationSource.CLOUD_MODEL else "local"
        if category is ActivityCategory.UNKNOWN:
            reason = f"The {provider_label} model reported insufficient evidence."
        elif model_reason:
            reason = model_reason
        else:
            reason = f"The {provider_label} model classified using supplied observation fields."
        return ActivityClassification(
            category,
            confidence,
            reason,
            evidence_fields,
            source,
            secondary_category=secondary_category,
            learning_mode=learning_mode,
            topic=topic,
            domain=resolved_domain,
            activity_label=activity_label,
        )

    @staticmethod
    def _matching_evidence(
        terms: tuple[str, ...],
        text_fields: list[str],
    ) -> tuple[str, ...]:
        evidence: list[str] = []
        for term in terms:
            term_lower = term.casefold()
            for field in text_fields:
                if term_lower in field.casefold():
                    evidence.append(f"signal:{term_lower.strip()}")
                    break
        return tuple(evidence)

    @staticmethod
    def _same_recent_context(
        observation: ActivityObservation,
        previous: ClassifiedObservation | None,
    ) -> bool:
        if previous is None:
            return False
        prior = previous.observation
        elapsed = (observation.observed_at - prior.observed_at).total_seconds()
        same_app = observation.application.casefold() == prior.application.casefold()
        if not (0 <= elapsed <= 180 and same_app):
            return False
        if (
            observation.domain
            and prior.domain
            and observation.domain.casefold() != prior.domain.casefold()
        ):
            return False
        return (
            observation.window_title.casefold() == prior.window_title.casefold()
            or not observation.screen_changed
        )
