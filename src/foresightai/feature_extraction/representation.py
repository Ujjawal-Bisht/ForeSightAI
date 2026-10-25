
"""
Canonical text representation for ForeSightAI.

Converts validated review feature extractions into deterministic,
human-readable text suitable for downstream embedding models.
"""

from __future__ import annotations

from foresightai.feature_extraction.schema import ReviewFeatureExtraction


def _format_items(items: list[str]) -> str:
    """Format a list consistently, including when it is empty."""
    return "; ".join(items) if items else "None identified."


def build_representation_text(
    features: ReviewFeatureExtraction,
) -> str:
    """
    Convert extracted review features into canonical text.

    Field order is fixed. List item order is preserved.
    No new customer characteristics or features are inferred.

    Args:
        features: Validated feature extraction for one review.

    Returns:
        Canonical text representation of the extracted features.

    Raises:
        TypeError: If features is not a ReviewFeatureExtraction.
    """
    if not isinstance(features, ReviewFeatureExtraction):
        raise TypeError(
            "features must be a ReviewFeatureExtraction instance."
        )

    aspects = (
        "; ".join(
            f"{item.aspect} ({item.sentiment})"
            for item in features.aspects
        )
        or "None identified."
    )

    lines = [
        f"Overall sentiment: {features.overall_sentiment}.",
        f"Product aspects: {aspects}",
        f"Pain points: {_format_items(features.pain_points)}",
        f"Preferences: {_format_items(features.preferences)}",
        f"Feature requests: {_format_items(features.feature_requests)}",
        (
            "Behavioral signals: "
            f"{_format_items(features.behavioral_signals)}"
        ),
    ]

    return "\n".join(lines)


__all__ = ["build_representation_text"]
