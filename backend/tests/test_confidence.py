from confidence_scoring import calculate_confidence, is_corroborated


def test_single_source_cannot_be_high():
    result = calculate_confidence(9, 9, 5, 10, corroborated=False)
    assert result.confidence_level == "Medium"
    assert result.overall_score == 7.9
    assert result.capped and result.uncapped_score == 8.3


def test_corroborated_result_can_be_high():
    result = calculate_confidence(9, 9, 9, 10, corroborated=True)
    assert result.confidence_level == "High"
    assert not result.capped


def test_cap_does_not_touch_medium_or_low_scores():
    assert calculate_confidence(7, 7, 5, 7, corroborated=False).overall_score == 6.6
    assert calculate_confidence(2, 2, 5, 2, corroborated=False).confidence_level == "Low"


def test_weights_add_up():
    assert calculate_confidence(10, 10, 10, 10).overall_score == 10.0


def test_corroborated_needs_an_agreeing_pair():
    assert not is_corroborated([])
    assert not is_corroborated([{"relation_type": "Contradicts"}])
    assert is_corroborated([{"relation_type": "Contradicts"}, {"relation_type": "Agrees"}])
