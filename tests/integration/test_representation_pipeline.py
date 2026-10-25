
import pytest

from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.feature_extraction.representation import (
    build_representation_text,
)


@pytest.mark.integration
def test_schema_to_canonical_representation_pipeline():
    raw_data = {
        "overall_sentiment": "negative",
        "aspects": [
            {"aspect": "reliability", "sentiment": "negative"},
        ],
        "pain_points": ["frequent crashes"],
        "preferences": ["stable operation"],
        "feature_requests": [],
        "behavioral_signals": ["reliability_focused"],
    }

    features = ReviewFeatureExtraction.model_validate(raw_data)
    representation = build_representation_text(features)

    lines = representation.splitlines()

    assert len(lines) == 6
    assert lines[0] == "Overall sentiment: negative."
    assert lines[1] == "Product aspects: reliability (negative)"
    assert lines[2] == "Pain points: frequent crashes"
    assert lines[3] == "Preferences: stable operation"
    assert lines[4] == "Feature requests: None identified."
    assert lines[5] == "Behavioral signals: reliability_focused"
