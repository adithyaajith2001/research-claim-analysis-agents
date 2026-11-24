# Proposal draft notes (starting point only)

KSCST's declaration says AI tools must not generate the core technical
content of the proposal. Treat this file as an outline of facts taken from the
project. Rewrite every section in your own words, keep only what is true, and
fill the [brackets] with real results before submitting. Tell your guide how
this outline was produced.

## Problem
Papers about language models report benchmark numbers (MMLU, GSM8K, ...).
Students and reviewers check them by hand, one table at a time, and different
papers often report different numbers for the same model. There is no simple
tool that finds the reported result, shows where it came from, and compares it
across papers.

## What exists, and what is different here
State only what you have verified. Candidates to compare against: leaderboard
sites (they list scores, but do not trace each number to a table in a paper),
general paper search (finds papers, does not extract or compare numbers).
Difference to claim, if you confirm it: each result is traced to a table row
and checked against the paper's own text, then compared across papers with a
stated rule (agree within 3.0 points), and the score shows how it was built.
Do not claim novelty you have not checked; add the sources you looked at.

## Hypothesis
The tool's "Found in paper" check agrees with a person's manual check on at
least [X]% of extracted claims. Choose X after your first labelled sample, and
report the real figure with its 95% interval even if it is lower.

## Objectives
1. Measure extraction precision and recall against a hand-labelled set of
   [N] claims from [M] papers, labelled by [names], with a second person
   labelling a sample to report agreement.
2. Add support for uploaded PDFs (done) and report results on [K] papers.
3. Widen benchmark and model coverage and report the coverage numbers.
4. Collect written feedback from [faculty names] who used the tool.

## Methodology (current system)
Retrieve papers (arXiv, Semantic Scholar, CrossRef) -> extract numeric claims
(table readers plus a language model) -> verify against the paper's text ->
score evidence strength -> compare across papers -> combine into a confidence
score (weights 40/30/20/10; a single source cannot reach High).

## Experiments (Feb - Apr 2027)
- Feb: label 100-200 claims; compute precision, recall, intervals.
- Mar: fix the most common error types found; re-measure on a new sample.
- Apr: expert feedback, final report. Report limitations as found.

## Data
Public papers (arXiv and open-access sources). State honestly that this is
not Karnataka-specific data. If you want a local angle, use theses or papers
from Karnataka institutions with their permission.

## Practical use
Checking the literature review of a student thesis or a faculty paper:
upload the PDF, review the extracted claims, share a read-only report.

## Known limitations (include in the proposal)
See `USE_CASE_AND_LIMITATIONS.md`.
