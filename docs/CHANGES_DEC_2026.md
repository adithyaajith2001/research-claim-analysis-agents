# Changes on the `improvements` branch (2 Dec 2026)

Built on `combined-work` v43. One commit per change, so any change can be
reviewed or reverted on its own.

| # | Change | Files | Why |
|---|---|---|---|
| 1 | Single-source results capped at Medium (score held at 7.9, uncapped score shown) | `confidence_scoring.py`, `test_pipeline.py`, dashboard, PDF | The README said a single source cannot reach High, but the code allowed up to 9.0 |
| 2 | Evidence-strength scorer is told which table cell holds the value; a "not shown" score is corrected when verification scored 9+ | `evidence_strength_agent.py` | The scorer gave about 4.0 to rows that verification scored 9.0 |
| 3 | Skeptic agent reviews five fixed questions with Gemini and gives reasons; whole-word keyword fallback | `agents/skeptic/agent.py`, dashboard | The keyword check was weak (and matched "not" inside "another") |
| 4 | Feedback loops: second-source search when only one paper reports the result; scorer second look when it disagrees with verification by more than 4 | `test_pipeline.py`, `main.py`, `evidence_strength_agent.py` | Makes the agents act on each other, not just run in a line |
| 5 | Evidence-weighted contradiction severity (FR8) used in the agreement score | `test_pipeline.py`, dashboard | FR8 was listed as not implemented |
| 6 | CSV export of claims and comparisons | `frontend/src/utils/reportCsv.js`, dashboard | Promised in the data-flow diagram |
| 7 | Plain-LLM baseline and compare step | `backend/evaluation/` | A system paper needs "ours vs baseline" |
| 8 | Offline pytest suite (29 tests) | `backend/tests/` | Testing and validation section |

## What still needs a live run (needs your Gemini key)

These were checked offline with a fake Gemini client only.

1. Run `MMLU accuracy of Mistral 7B` and `MMLU accuracy of Llama 2 13B`.
   Check the skeptic concerns, the evidence-strength reasoning, and whether
   the second-source search found a paper.
2. Fill `evaluation/expected.csv`, then run `baseline` and `compare`
   (see `backend/evaluation/README.md`).
3. Fill rows 3 to 5 of `docs/TEST_RESULTS.md`.
4. Try `RCAI_BENCHMARKS=extended` on the Mistral 7B paper.
5. Look for the missed Mistral HumanEval value (30.5). The table validator
   accepts it (see `tests/test_extraction_rules.py`), so the loss happens
   earlier: chunking or Gemini's proposals.

## Effect on speed and on earlier results

- The skeptic now makes one Gemini call per claim, and the second-source
  search can add a second pass when only one paper reports the result.
  Runs that need it take longer. Set `RCAI_FOLLOWUP=off` to skip the search.
- Prompts changed, so saved Gemini answers for the scorer no longer match
  and earlier scores will differ. Re-run the queries in `TEST_RESULTS.md`
  before quoting any score.
