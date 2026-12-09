import claim_extraction_agent as cea
from query_model import claim_matches_any, extract_query_models

ROW = "Header:\nModel | MMLU | HellaSwag | GSM8K | HumanEval\nRow:\nMistral 7B | 60.1% | 81.3% | 52.2% | 30.5%"


def claim(benchmark, value):
    return {
        "benchmark_name": benchmark,
        "reported_value": value,
        "source_sentence": ROW,
        "model_name": "Mistral 7B",
        "claim": f"Mistral 7B achieves {value}% on {benchmark}",
    }


def test_value_must_sit_in_the_named_column():
    assert cea._table_value_matches_benchmark(claim("MMLU", 60.1))
    assert cea._table_value_matches_benchmark(claim("HumanEval", 30.5))
    assert not cea._table_value_matches_benchmark(claim("MMLU", 52.2))


def test_value_must_appear_in_source():
    assert cea._numeric_value_appears_in_source("60.1", "Mistral 7B achieves 60.1% on MMLU.")
    assert not cea._numeric_value_appears_in_source("61.0", "Mistral 7B achieves 60.1% on MMLU.")


def test_model_size_in_name_is_not_a_second_value():
    assert cea._claim_contains_exactly_one_reported_value(
        {"claim": "Llama 3 405B achieves 88.6 on MMLU", "reported_value": 88.6}
    )


def test_query_model_matching():
    assert extract_query_models("MMLU accuracy of Mistral 7B") == ["Mistral 7B"]
    assert claim_matches_any(["Gemma 2 27B"], "Gemma-2 27B", "")
    assert not claim_matches_any(["Gemma 2 27B"], "Gemma 2 9B", "")


WIDE_TABLE = (
    "Table 2: Comparison of Mistral 7B with Llama.\n"
    "Model Modality MMLU HellaSwag WinoG PIQA Arc-e Arc-c NQ TriviaQA HumanEval MBPP MATH GSM8K\n"
    "LLaMA 2 13B Pretrained 55.6% 80.7% 72.9% 80.8% 75.2% 48.8% 29.0% 69.6% 18.9% 35.4% 6.0% 34.3%\n"
    "Mistral 7B Instruct Finetuned 55.0% 70.0% 70.0% 80.0% 70.0% 50.0% 20.0% 60.0% 25.0% 40.0% 10.0% 40.0%\n"
    "Mistral 7B Pretrained 60.1% 81.3% 75.3% 83.0% 80.0% 55.5% 28.8% 69.9% 30.5% 47.5% 13.1% 52.2%\n"
)


def _validated(raw):
    raw = cea._normalize_gemini_claim_schema(raw)
    raw["_validation_context"] = raw["source_sentence"]
    cea._reconstruct_recovery_evidence(raw, raw["source_sentence"], full_text=WIDE_TABLE)
    cea._normalize_malformed_whitespace_table_evidence(raw)
    return cea._validate_claim(raw)


def test_wide_table_row_reader_finds_humaneval():
    claims = cea._table_row_claims(WIDE_TABLE, ["Mistral 7B"], ["HumanEval"])
    assert [c["reported_value"] for c in claims] == [30.5]
    assert _validated(claims[0])


def test_wide_table_row_reader_other_model_and_column():
    claims = cea._table_row_claims(WIDE_TABLE, ["Llama 2 13B"], ["MMLU", "GSM8K"])
    assert sorted(c["reported_value"] for c in claims) == [34.3, 55.6]


def test_instruct_row_is_not_the_base_model():
    claims = cea._table_row_claims(WIDE_TABLE, ["Mistral 7B"], ["MMLU"])
    assert [c["reported_value"] for c in claims] == [60.1]


def test_prose_is_not_a_table():
    assert cea._table_row_claims(
        "Mistral 7B beats Llama on MMLU and GSM8K by 5 points in 2023.", ["Mistral 7B"], ["MMLU"]
    ) == []
