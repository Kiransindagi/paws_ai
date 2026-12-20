"""Modular dashboard UI components."""

from paws_ai.dashboard.components.calendar_goals import (
    DailyGoalsCard,
    MiniMonthCalendarCard,
)
from paws_ai.dashboard.components.cards import (
    BasisTag,
    CollapsibleCard,
    DarkFocusCard,
    StatusPill,
    SurfaceCard,
)
from paws_ai.dashboard.components.charts import (
    CategoryBarChart,
    DailyUsageChart,
    PillBarTrendChart,
    Sparkline,
    category_color,
)
from paws_ai.dashboard.components.metrics import (
    HeroOverviewCard,
    MetricTile,
    format_duration,
)
from paws_ai.dashboard.components.navigation import (
    SECTION_NAMES,
    FloatingNavRail,
    TopHeaderBar,
)

__all__ = [
    "BasisTag",
    "CategoryBarChart",
    "CollapsibleCard",
    "DailyGoalsCard",
    "DailyUsageChart",
    "DarkFocusCard",
    "FloatingNavRail",
    "HeroOverviewCard",
    "MetricTile",
    "MiniMonthCalendarCard",
    "PillBarTrendChart",
    "SECTION_NAMES",
    "Sparkline",
    "StatusPill",
    "SurfaceCard",
    "TopHeaderBar",
    "category_color",
    "format_duration",
]
