"""
confidence_scoring.py

WHAT:
Combines outputs from multiple agents into one Overall Confidence Score.

WHY:
Each individual agent evaluates only one aspect of a research claim.
This module aggregates those evaluations into a single confidence value
that can be displayed on the dashboard.

Author: Malavika Krishna
"""

from dataclasses import dataclass


# --------------------------------------------------
# Weights
# --------------------------------------------------

WEIGHTS = {
    "evidence_strength": 0.40,
    "verification": 0.30,
    "contradiction": 0.20,
    "skeptic": 0.10,
}


# A result that no second paper confirms can be at most Medium.
# The score is held just under the High threshold so the number and the
# label never disagree; the uncapped score is kept for transparency.
HIGH_THRESHOLD = 8.0
MEDIUM_THRESHOLD = 6.0
SINGLE_SOURCE_MAX_SCORE = 7.9


@dataclass
class ConfidenceResult:
    overall_score: float
    confidence_level: str
    breakdown: dict
    corroborated: bool = True
    capped: bool = False
    uncapped_score: float = None


def is_corroborated(contradiction_results) -> bool:
    """True when at least one other paper agrees with the result."""
    return any(
        (item or {}).get("relation_type") == "Agrees"
        for item in (contradiction_results or [])
    )


def calculate_confidence(
    evidence_strength: float,
    verification_score: float,
    contradiction_score: float,
    skeptic_score: float,
    corroborated: bool = True,
):
    """
    Parameters
    ----------
    evidence_strength : float
        Output of Evidence Strength Agent (0-10)

    verification_score : float
        Output of Verification Agent (0-10)

    contradiction_score : float
        Output of Contradiction Agent (0-10)
        Higher means fewer contradictions.

    skeptic_score : float
        Output of Skeptic Agent (0-10)
        Higher means stronger resistance to skeptical checks.

    corroborated : bool
        False when no second paper agrees with the result. Such a
        result is capped at Medium (score at most 7.9).

    Returns
    -------
    ConfidenceResult
    """

    overall = (
        evidence_strength * WEIGHTS["evidence_strength"]
        + verification_score * WEIGHTS["verification"]
        + contradiction_score * WEIGHTS["contradiction"]
        + skeptic_score * WEIGHTS["skeptic"]
    )

    overall = round(overall, 2)
    uncapped = overall
    capped = False

    if not corroborated and overall >= HIGH_THRESHOLD:
        overall = SINGLE_SOURCE_MAX_SCORE
        capped = True

    if overall >= HIGH_THRESHOLD:
        level = "High"

    elif overall >= MEDIUM_THRESHOLD:
        level = "Medium"

    else:
        level = "Low"

    return ConfidenceResult(
        overall_score=overall,
        confidence_level=level,
        breakdown={
            "Evidence Strength": evidence_strength,
            "Verification": verification_score,
            "Contradiction": contradiction_score,
            "Skeptic": skeptic_score,
        },
        corroborated=corroborated,
        capped=capped,
        uncapped_score=uncapped,
    )


if __name__ == "__main__":

    result = calculate_confidence(
        evidence_strength=8.9,
        verification_score=8.2,
        contradiction_score=9.1,
        skeptic_score=7.8,
    )

    print(result)