import test_pipeline as tp
from contradiction_agent import _classify


def test_gap_thresholds():
    assert _classify(2.2) == ("Agrees", "Low")
    assert _classify(4.0) == ("Contradicts", "Medium")
    assert _classify(6.0) == ("Contradicts", "High")


def test_strong_vs_strong_conflict_is_raised():
    assert tp.evidence_weighted_severity("Contradicts", "Medium", 8, 7.5) == "High"


def test_conflict_with_weak_evidence_is_lowered():
    assert tp.evidence_weighted_severity("Contradicts", "High", 8, 4) == "Medium"
    assert tp.evidence_weighted_severity("Contradicts", "Medium", 4, 8) == "Low"


def test_agreement_score_is_evidence_weighted():
    pairs = [
        {"claim_a_id": 1, "claim_b_id": 2, "relation_type": "Contradicts", "severity": "Medium"},
        {"claim_a_id": 1, "claim_b_id": 3, "relation_type": "Agrees", "severity": "Low"},
    ]
    claims = [
        {"claim_id": 1, "evidence_strength_score": 8},
        {"claim_id": 2, "evidence_strength_score": 7.5},
        {"claim_id": 3, "evidence_strength_score": 4},
    ]
    tp.apply_evidence_weights(pairs, claims)
    assert pairs[0]["evidence_weighted_severity"] == "High"
    # High conflict (0) weighted 7.75, agreement (10) weighted 6.0
    assert tp.calculate_contradiction_confidence(pairs) == round(60 / 13.75, 2)


def test_no_pairs_is_neutral():
    assert tp.calculate_contradiction_confidence([]) == 5.0
