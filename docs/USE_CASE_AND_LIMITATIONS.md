# Intended use and known limitations

This note records what ResearchClaimAI is meant for and where it falls short,
as found while building and testing it. It is project documentation, not a
claim of accuracy: no accuracy figure exists until the evaluation in
`backend/evaluation/` has been labelled by people.

## Intended use

Checking the numbers that research papers report about language models.
A student or faculty member asks "MMLU accuracy of Mistral 7B", or uploads a
paper, and the tool finds the reported result, shows the table row it came
from, and compares it with what other papers report.

Possible fits with the KSCST SPP 50th Series broad themes (the guide and the
SPP coordinator decide which one applies; these are candidates only):

- Theme 4, Artificial intelligence, data science and digital technology
  (natural language processing and generative AI; decision-support systems).
- Theme 11 or 13, governance / education and digital society (research
  integrity support for students and faculty).

It is a research aid. It does not replace reading the paper.

## What has been checked so far

- Confirmed against the paper's own table: Mistral 7B MMLU 60.1, Mistral 7B
  GSM8K 52.2, Gemma 2 27B MMLU 75.2 (`TEST_RESULTS.md`, rows 1, 2 and 6).
- One uploaded paper (Mistral 7B): the 9 numbers extracted all matched the
  table row shown. This is one paper and 9 claims; it is not an accuracy
  estimate.
- Rows 3 to 5 in `TEST_RESULTS.md` have not been filled in.

## Known limitations

Scope
- Only 8 benchmarks are read by default (MMLU, MMLU-Pro, GSM8K, HumanEval,
  HellaSwag, TruthfulQA, BIG-Bench, BBH). The Mistral 7B paper's table has
  12 benchmark columns, so 8 of them are skipped by design.
- A wider set (WinoGrande, PIQA, ARC-Easy, ARC-Challenge, TriviaQA,
  NaturalQuestions, MBPP) can be switched on with `RCAI_BENCHMARKS=extended`
  in `backend/.env`. It is off by default because it makes the extractor read
  more of each paper (more Gemini calls, slower runs). Its table-column
  mapping was checked offline on one table; it has not been run with live
  Gemini calls. "MATH" is left out because it is also an ordinary word.
- Papers come from arXiv, Semantic Scholar and CrossRef only.

Reading papers
- Results are read from the PDF text. Scanned PDFs are not supported.
- Some results are missed. On the Mistral 7B paper the HumanEval value (30.5)
  was not extracted although the table check accepts it; the cause is
  upstream of validation and has not been found.
- An uploaded paper keeps every model in its tables, so comparison rows for
  other models (for example Llama 2 in the Mistral 7B paper) appear as
  claims.
- The title of an uploaded paper is guessed from its first lines.

Scoring
- The evidence-strength score comes from a small language model and is
  sometimes inconsistent with the evidence: for several Llama 2 rows it said
  the number was "not shown" while the number was in the row displayed. This
  lowers the overall score. The verification check, which is not an AI model,
  scored the same rows 9.0 and "Found in paper".
- With one paper there is nothing to compare, so the cross-paper check is
  neutral (5.0) and confidence is capped at Medium (7.9). The system now
  searches once more for a second source before giving up.
- The skeptic is now a language-model review of five fixed questions with
  reasons (Dec 2026). It sees only the claim's evidence, not the whole
  paper. If the model call fails it falls back to a whole-word keyword check,
  which is a weak signal.
- Results can differ slightly between runs because retrieval returns
  different papers over time. Extraction and scoring use temperature 0.

Running it
- One analysis runs at a time.
- It depends on the Gemini API; a free-tier quota limits speed.
- A shared report link shows a read-only copy to anyone who has the link, and
  only works for people who can reach the backend (for another computer,
  run the backend with `--host 0.0.0.0` and set `VITE_API_URL` in the
  frontend to that computer's address). The owner can stop sharing at any time.

## Disclosure

Parts of this project were developed with an AI coding assistant. The team
should state this to the guide and the SPP coordinator and follow the
institution's and KSCST's rules on AI use when preparing any submission.
