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
