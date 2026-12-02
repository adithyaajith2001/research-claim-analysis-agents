# Accuracy evaluation

Measures how often ResearchClaimAI extracts the right result, compared with a
person reading the same papers. The labels must come from people; the script
never guesses them.

1. Start the backend (`uvicorn main:app --reload`).
2. From the `backend` folder, collect claims:

       python evaluation/evaluate.py collect --queries evaluation/queries.txt --out evaluation/labels.csv

3. Open `labels.csv` in Excel. For every row open the paper and check the table.
   Fill `human_correct` with `yes` or `no`. A second person should label a
   sample of rows so you can report how often you agree.
4. List results the system missed in `missed.csv` (copy `missed_template.csv`).
5. Score:

       python evaluation/evaluate.py score --labels evaluation/labels.csv --missed evaluation/missed.csv

The report (`evaluation/report.md`) gives precision, recall, how well the
"Found in paper" check agrees with the person, and 95% intervals. Report the
interval, not only the percentage, and say who labelled the data.

## Compare with a plain language model (baseline)

This answers "is the system better than just asking an LLM?".

1. Open `evaluation/expected.csv` and fill in `published_value` for every
   question, from the model's own paper (three are already filled in from
   `docs/TEST_RESULTS.md`). Rows left blank are skipped.
2. Ask Gemini each question directly, with no retrieval and no checking:

       python evaluation/evaluate.py baseline --queries evaluation/queries.txt --out evaluation/baseline.csv

3. With the backend running, compare both against the published values:

       python evaluation/evaluate.py compare --expected evaluation/expected.csv --baseline evaluation/baseline.csv

`evaluation/comparison.md` gives correct / wrong / no answer for each system
with 95% intervals. The system counts as correct when any value it returns
matches the published one (within 0.05), so also look at the labelled
precision above, which checks every value it returns.
