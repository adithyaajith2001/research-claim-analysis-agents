import test_pipeline as tp


def fake_run_factory(second_corroborated=True):
    calls = []

    def fake_run(query, max_results=8, progress_callback=None, papers_override=None, keep_query_filter=False):
        calls.append({"override": papers_override, "filter": keep_query_filter})
        if papers_override is None:
            return {"claims": [1], "papers": [{"id": "own"}], "confidence": {"corroborated": False}}
        return {"claims": [1, 2], "papers": papers_override, "confidence": {"corroborated": second_corroborated}}

    return fake_run, calls


def test_followup_query_names_model_and_benchmark():
    queries = tp.build_followup_queries("MMLU accuracy of Mistral 7B")
    assert queries and "Mistral 7B" in queries[0] and "baseline" in queries[0]


def test_single_source_triggers_second_search(monkeypatch):
    fake_run, calls = fake_run_factory()
    monkeypatch.setattr(tp, "run_pipeline", fake_run)
    monkeypatch.setattr(tp, "get_papers_from_retrieval", lambda q, max_results=8: [{"id": "own"}, {"id": "new"}])

    result = tp.run_pipeline_with_followup("MMLU accuracy of Mistral 7B")

    assert len(calls) == 2
    assert calls[1]["filter"] is True
    assert [p["id"] for p in calls[1]["override"]] == ["own", "new"]  # no duplicates
    assert result["followup"] == {
        "attempted": True,
        "query": tp.build_followup_queries("MMLU accuracy of Mistral 7B")[0],
        "papers_added": 1,
        "corroborated": True,
    }


def test_no_new_papers_keeps_first_answer(monkeypatch):
    fake_run, calls = fake_run_factory()
    monkeypatch.setattr(tp, "run_pipeline", fake_run)
    monkeypatch.setattr(tp, "get_papers_from_retrieval", lambda q, max_results=8: [{"id": "own"}])

    result = tp.run_pipeline_with_followup("MMLU accuracy of Mistral 7B")

    assert len(calls) == 1
    assert result["followup"]["attempted"] and result["followup"]["papers_added"] == 0


def test_corroborated_first_pass_does_not_search(monkeypatch):
    monkeypatch.setattr(
        tp, "run_pipeline",
        lambda **kw: {"claims": [1], "papers": [], "confidence": {"corroborated": True}},
    )
    monkeypatch.setattr(tp, "get_papers_from_retrieval", lambda *a, **k: 1 / 0)
    result = tp.run_pipeline_with_followup("MMLU accuracy of Mistral 7B")
    assert result["followup"]["attempted"] is False
