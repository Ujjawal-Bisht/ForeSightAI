"""Identify product aspects in free-form change descriptions."""

import re
from dataclasses import dataclass


ASPECT_TERMS = {
    "startup time": (
        "startup time", "start up time", "launch time", "boot time", "startup",
        "start up faster", "launch faster", "time to launch", "time to start",
    ),
    "performance": ("performance", "responsiveness", "latency", "speed"),
    "reliability": ("reliability", "crash", "crashes", "stability"),
    "navigation": ("navigation", "sidebar", "menu", "taskbar"),
    "pricing": ("pricing", "subscription", "price"),
    "accessibility": ("accessibility", "screen reader", "keyboard navigation"),
    "security": ("security", "authentication", "privacy"),
    "activity history": ("snapshots of activity", "on screen activity"),
    "compatibility": ("compatibility", "supported platform", "operating system"),
    "documentation": ("documentation", "help guide", "tutorial"),
    "installation": ("installation", "installer", "setup"),
}

RELATED_TERMS = {
    "startup time": ("performance", "responsiveness", "speed", "loading time", "load time"),
    "navigation": ("interface", "usability"),
    "reliability": ("bugs", "stability"),
}
ASPECT_TYPES = {
    "startup time": "performance",
    "navigation": "usability",
    "activity history": "privacy",
}


@dataclass(frozen=True)
class ChangeAnalysis:
    description: str
    change_types: tuple[str, ...]
    affected_aspects: tuple[str, ...]


def contains_term(text: str, term: str) -> bool:
    normalized = " ".join(re.findall(r"[^\W_]+", text.casefold()))
    return f" {term} " in f" {normalized} "


def analyze_change(description: str) -> ChangeAnalysis:
    description = description.strip()
    if not description:
        raise ValueError("A proposed product change is required.")
    aspects = tuple(
        aspect for aspect, terms in ASPECT_TERMS.items()
        if any(contains_term(description, term) for term in terms)
    )
    change_types = tuple(dict.fromkeys(ASPECT_TYPES.get(aspect, aspect) for aspect in aspects))
    return ChangeAnalysis(description, change_types, aspects)
