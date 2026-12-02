from types import SimpleNamespace

import evidence_strength_agent as esa
from fakes import FakeGemini

ROW = SimpleNamespace(
    claim_text="Llama 2 13B scores 54.8 on MMLU",
    benchmark_name="MMLU",
    reported_value="54.8",
    value_type="percentage",
    evaluation_setting="5-shot",
)
EVIDENCE = "Header:\nModel | MMLU | GSM8K\nRow:\nLlama 2 13B | 54.8 | 28.7"


def test_locates_value_in_table_cell():
    evidence = esa.normalize_table_evidence(EVIDENCE)
    assert esa.locate_value_in_evidence(evidence, "54.8%") == 'row "Llama 2 13B", column "MMLU"'
    assert esa.locate_value_in_evidence(evidence, "99.9") is None


def test_locates_value_in_prose():
    assert esa.locate_value_in_evidence("It reaches 60.1% on MMLU.", 60.1) == "the evidence text"


def test_prompt_tells_scorer_where_the_value_is():
    client = FakeGemini({"evidence_strength_score": 7, "reasoning": "Clear table row."})
    esa.score_claim(ROW, EVIDENCE, "ctx", client, verification_score=9.0)
    assert 'column "MMLU"' in client.prompts[0]


def test_disagreement_sends_claim_back_once():
    client = FakeGemini(
        {"evidence_strength_score": 3, "reasoning": "The value is not shown."},
        {"evidence_strength_score": 7, "reasoning": "Own table, setting stated."},
    )
    score, reasoning = esa.score_claim(ROW, EVIDENCE, "ctx", client, verification_score=9.0)
    assert score == 7.0
    assert len(client.prompts) == 2 and "SECOND LOOK" in client.prompts[1]
    assert "first score was 3.0" in reasoning


def test_wrong_not_shown_judgement_is_corrected():
    client = FakeGemini(
        {"evidence_strength_score": 3, "reasoning": "Not shown in the row."},
        {"evidence_strength_score": 3.5, "reasoning": "Still not shown."},
    )
    score, reasoning = esa.score_claim(ROW, EVIDENCE, "ctx", client, verification_score=9.0)
    assert score == esa.RUBRIC_ANCHOR
    assert "Adjusted from 3.5" in reasoning


def test_real_concern_is_kept():
    # Verification did not confirm the value, so a low score stands.
    client = FakeGemini({"evidence_strength_score": 3, "reasoning": "Sub-score only, not the headline."})
    score, _ = esa.score_claim(ROW, EVIDENCE, "ctx", client, verification_score=5.0)
    assert score == 3.0
    assert len(client.prompts) == 1
