from agents.skeptic.agent import SkepticAgent, normalize_checks, score_checks
from fakes import FakeGemini

EVIDENCE = [{"paper_id": "p1", "text": "Header:\nModel | MMLU (5-shot)\nRow:\nMistral 7B | 60.1"}]
FIELDS = {"model_name": "Mistral 7B", "benchmark_name": "MMLU", "reported_value": "60.1"}


def answer(**verdicts):
    keys = ["setting_stated", "headline_score", "own_result", "right_model", "no_hedging"]
    return {"checks": {k: {"verdict": verdicts.get(k, "ok"), "reason": f"{k} reason"} for k in keys}}


def test_all_ok_is_neutral():
    result = SkepticAgent().analyze_evidence("c", EVIDENCE, FIELDS, FakeGemini(answer()))
    assert result["method"] == "llm"
    assert result["neutral_evidence"] and not result["concerns"]


def test_concerns_raise_doubt_and_carry_reasons():
    client = FakeGemini(answer(headline_score="concern", right_model="concern"))
    result = SkepticAgent().analyze_evidence("c", EVIDENCE, FIELDS, client)
    assert result["contradicting_evidence"]  # 0.25 + 0.25 = 0.5 doubt
    assert any("headline score" in text for text in result["concerns"])


def test_unparseable_answer_falls_back_to_keywords():
    result = SkepticAgent().analyze_evidence("c", EVIDENCE, FIELDS, FakeGemini("not json"))
    assert result["method"] == "keywords"


def test_keywords_match_whole_words_only():
    result = SkepticAgent()._keyword_review("c", [{"text": "Another strong button result."}])
    assert result["neutral_evidence"][0]["matched_keywords"] == []


def test_score_checks_and_normalize():
    checks = normalize_checks({"checks": {"setting_stated": "concern", "own_result": {"verdict": "unclear"}}})
    # setting 0.20 + own_result 0.20*0.4 + three missing answers as unclear
    assert score_checks(checks) == round(0.20 + 0.08 + (0.25 + 0.25 + 0.10) * 0.4, 3)
