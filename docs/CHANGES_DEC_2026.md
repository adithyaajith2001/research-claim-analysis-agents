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
| 8 | Offline pytest suite | `backend/tests/` | Testing and validation section |
| 9 | Server-side sign-in check: Firebase tokens verified by the backend, signed session tokens, history only for its owner, 20 new analyses per account per day | `backend/auth.py`, `main.py`, `authService.js` | Needed before the site is public: otherwise anyone could spend the Gemini key or read another account's history |
| 10 | Direct reader for the asked model's row in wide results tables | `claim_extraction_agent.py` | Recovers values Gemini skips; the Mistral 7B HumanEval 30.5 is now found even if Gemini proposes nothing |
| 11 | Paper network on the comparisons tab | `components/dashboard/PaperNetwork.jsx` | The promised citation graph, drawn from the report's own comparisons |
| 12 | Deployment: `render.yaml`, `frontend/vercel.json`, `docs/DEPLOY.md` | | Render (backend) + Vercel (frontend), free plans |
| 13 | Gemini fix: API version pinned to v1beta, `GEMINI_MODEL` setting, automatic fallback when a model is not found | `llm_utils.py`, `config.py` | On the server every Gemini call failed: google-genai 3.x defaults to v1, which does not serve `gemini-flash-lite-latest` |
| 14 | Claim checking: type "Mistral 7B scores 64% on MMLU" and get Matches / Close / Not supported against the papers | `frontend/src/utils/claimCheck.js`, dashboard, PDF | Checks a specific number, not just looks one up |

## Live site (9 Dec 2026)

- Website: https://researchclaimai.vercel.app (Vercel, branch `improvements`, folder `frontend`)
- Backend: https://researchclaimai-api.onrender.com (Render, free plan, Singapore)
- Tested live: "MMLU accuracy of Mistral 7B" gives 60.1 (matches the paper);
  "GSM8K accuracy of Mistral 7B" gives 52.2 (Mistral 7B paper) and 50.0
  (Mixtral paper), compared as agreeing; the claim "Mistral 7B scores 64%
  on MMLU" is marked not supported (closest 60.1).
- Render does not redeploy by itself: after a push, Render dashboard →
  researchclaimai-api → Manual Deploy → Deploy latest commit.
- Sign-in: Email/Password is switched off in the Firebase project, so
  accounts fall back to the server, and Render's free plan wipes them on
  every restart. The Firebase project owner should turn on Email/Password and
  add `researchclaimai.vercel.app` to Authorized domains (Google sign-in
  needs the domain too).

## What still needs a live run (needs your Gemini key)

These were checked offline with a fake Gemini client only.

1. Run `MMLU accuracy of Mistral 7B` and `MMLU accuracy of Llama 2 13B`.
   Check the skeptic concerns, the evidence-strength reasoning, and whether
   the second-source search found a paper.
2. Fill `evaluation/expected.csv`, then run `baseline` and `compare`
   (see `backend/evaluation/README.md`).
3. Fill rows 3 to 5 of `docs/TEST_RESULTS.md`.
4. Try `RCAI_BENCHMARKS=extended` on the Mistral 7B paper.
5. Check that `HumanEval score of Mistral 7B` now returns 30.5 (the new
   table-row reader; tested offline on a copy of the paper's table layout,
   not on the real PDF text).
6. Turn on Email/Password in the Firebase console, then sign up again:
   accounts made before this change were stored only in the browser.

## Effect on speed and on earlier results

- The skeptic now makes one Gemini call per claim, and the second-source
  search can add a second pass when only one paper reports the result.
  Runs that need it take longer. Set `RCAI_FOLLOWUP=off` to skip the search.
- Prompts changed, so saved Gemini answers for the scorer no longer match
  and earlier scores will differ. Re-run the queries in `TEST_RESULTS.md`
  before quoting any score.
