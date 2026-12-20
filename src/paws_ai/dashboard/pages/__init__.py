"""Modular dashboard page views."""

from paws_ai.dashboard.pages.activity import ActivityPage
from paws_ai.dashboard.pages.insights import InsightsPage
from paws_ai.dashboard.pages.learning import LearningPage
from paws_ai.dashboard.pages.memory import MemoryPage
from paws_ai.dashboard.pages.overview import OverviewPage
from paws_ai.dashboard.pages.pet_studio import PetStudioPage
from paws_ai.dashboard.pages.privacy import PrivacyPage

__all__ = [
    "ActivityPage",
    "InsightsPage",
    "LearningPage",
    "MemoryPage",
    "OverviewPage",
    "PetStudioPage",
    "PrivacyPage",
]
