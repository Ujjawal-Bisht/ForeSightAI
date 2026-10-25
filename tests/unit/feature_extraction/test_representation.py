
import pytest

from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.feature_extraction.representation import (
    build_representation_text,
)


def test_build_representation_preserves_all_fields():
    features = ReviewFeatureExtraction.model_validate({
        "overall_sentiment": "mixed",
        "aspects": [
            {"aspect": "usability", "sentiment": "positive"},
            {"aspect": "performance", "sentiment": "negative"},
        ],
        "pain_points": ["slow startup"],
        "preferences": ["simple interface"],
        "feature_requests": ["faster startup"],
        "behavioral_signals": ["usability_focused"],
    })

    result = build_representation_text(features)

    assert "Overall sentiment: mixed." in result
    assert "usability (positive)" in result
    assert "performance (negative)" in result
    assert "Pain points: slow startup" in result
    assert "Preferences: simple interface" in result
    assert "Feature requests: faster startup" in result
    assert "Behavioral signals: usability_focused" in result


def test_build_representation_handles_empty_lists_and_unknown():
    features = ReviewFeatureExtraction.model_validate({
        "overall_sentiment": "unknown",
        "aspects": [],
        "pain_points": [],
        "preferences": [],
        "feature_requests": [],
        "behavioral_signals": [],
    })

    result = build_representation_text(features)

    assert "Overall sentiment: unknown." in result
    assert "Product aspects: None identified." in result
    assert "Pain points: None identified." in result
    assert "Preferences: None identified." in result
    assert "Feature requests: None identified." in result
    assert "Behavioral signals: None identified." in result


def test_build_representation_rejects_invalid_input_type():
    with pytest.raises(TypeError, match="ReviewFeatureExtraction"):
        build_representation_text({"overall_sentiment": "positive"})
