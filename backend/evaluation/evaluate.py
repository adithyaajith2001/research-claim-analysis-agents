"""
Measure how accurate ResearchClaimAI is, against a person's own check.

Two steps, both run from the backend folder with the backend already running:

1. COLLECT   python evaluation/evaluate.py collect --queries evaluation/queries.txt --out evaluation/labels.csv
   Runs every question through the backend and writes one row per claim the
   system extracted. Nothing is labelled yet.

2. LABEL     (by a person, in Excel)
   Open labels.csv. For each row, open the paper and look at the table it
   came from. Fill in the column human_correct with:
       yes  - the paper really reports this value for this model on this benchmark
       no   - the value, model or benchmark is wrong, or it is not in the paper
   Results the system MISSED go in a second file, missed.csv, with the columns
   query, paper_title, model, benchmark, value (one row per missed result).

3. SCORE     python evaluation/evaluate.py score --labels evaluation/labels.csv --missed evaluation/missed.csv
   Prints precision, recall, how well the verification step agrees with the
   person, and writes evaluation/report.md.

4. BASELINE  python evaluation/evaluate.py baseline --queries evaluation/queries.txt --out evaluation/baseline.csv
   Asks Gemini each question directly, with no retrieval and no checking
   (the "plain LLM" baseline). Needs GEMINI_API_KEY in backend/.env.

5. COMPARE   python evaluation/evaluate.py compare --expected evaluation/expected.csv --baseline evaluation/baseline.csv
   Runs each question through ResearchClaimAI and compares both systems with
   the published value written in expected.csv (filled in by a person from
   the model's own paper). Writes evaluation/comparison.md.

Only labels written by a person are counted. Rows left blank are skipped and
reported, never guessed.
"""

import argparse
import csv
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

LABEL_COLUMNS = [
    "query", "paper_title", "model", "benchmark", "reported_value",
    "claim", "source_text", "system_verdict", "verification_score",
    "evidence_strength", "human_correct", "human_note",
]


# ------------------------------------------------------------------
# collect
# ------------------------------------------------------------------

def verdict_of(claim):
    """Same rule the dashboard uses for 'Found in paper' / 'Weak match'."""
    verification = claim.get("verification") or {}

    if verification.get("supporting_evidence"):
        return "Found in paper"
    if verification.get("weak_evidence"):
        return "Weak match"

    try:
        score = float(claim.get("verification_score"))
    except (TypeError, ValueError):
        return "Not found in paper"

    if score >= 7.5:
        return "Found in paper"
    if score >= 4.5:
        return "Weak match"
    return "Not found in paper"


def source_text_of(claim):
    verification = claim.get("verification") or {}
    first = (
        (verification.get("supporting_evidence") or [None])[0]
        or (verification.get("evidence_results") or [None])[0]
        or (verification.get("weak_evidence") or [None])[0]
        or {}
    )
    return " ".join(str(first.get("evidence", "")).split())


def _headers():
    # With sign-in on, either run the backend with RCAI_AUTH=off (local) or
    # put a token from the browser (localStorage "loggedInUser".token) in RCAI_TOKEN.
    import os
    token = os.environ.get("RCAI_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def run_query(api, query, timeout_s=900):
    start = requests.post(
        f"{api}/api/jobs",
        json={"query": query, "max_results": 5, "refresh": True, "restart": False},
        headers=_headers(),
        timeout=60,
    )
    if start.status_code == 401:
        sys.exit(
            "The backend needs sign-in. Start it with RCAI_AUTH=off in backend/.env "
            "for evaluation runs, or set RCAI_TOKEN."
        )
    start.raise_for_status()
    job_id = start.json()["job_id"]

    began = time.time()
    while time.time() - began < timeout_s:
        time.sleep(3)
        job = requests.get(f"{api}/api/jobs/{job_id}", headers=_headers(), timeout=30).json()
        if job["status"] == "done":
            return job["result"]
        if job["status"] in ("error", "cancelled"):
            raise RuntimeError(job.get("message") or job["status"])
    raise TimeoutError("analysis took too long")


def collect(args):
    queries = [
        line.strip()
        for line in Path(args.queries).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    rows = []

    for number, query in enumerate(queries, 1):
        print(f"[{number}/{len(queries)}] {query}")
        try:
            result = run_query(args.api, query)
        except Exception as error:
            print(f"    failed: {error}")
            continue

        claims = result.get("claims") or []
        print(f"    {len(claims)} claims")

        for claim in claims:
            rows.append({
                "query": query,
                "paper_title": claim.get("paper_title", ""),
                "model": claim.get("model_name", ""),
                "benchmark": claim.get("benchmark", ""),
                "reported_value": claim.get("reported_value", ""),
                "claim": claim.get("claim", ""),
                "source_text": source_text_of(claim),
                "system_verdict": verdict_of(claim),
                "verification_score": claim.get("verification_score", ""),
                "evidence_strength": claim.get("evidence_strength_score", ""),
                "human_correct": "",
                "human_note": "",
            })

    with open(args.out, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=LABEL_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nWrote {len(rows)} rows to {args.out}")
    print("Next: fill in the human_correct column, then run the score step.")


# ------------------------------------------------------------------
# baseline: plain LLM, no retrieval, no checking
# ------------------------------------------------------------------

BASELINE_PROMPT = """Answer from your own knowledge. Question: {query}

Give the number as reported in the model's own paper or technical report.
If you do not know, say so instead of guessing.
Return ONLY JSON: {{"value": <number or null>, "paper": "<paper title or null>"}}"""


def _first_number(value):
    import re
    match = re.search(r"-?\d+(?:\.\d+)?", str(value if value is not None else ""))
    return float(match.group(0)) if match else None


def _gemini_client():
    import os
    from dotenv import load_dotenv
    here = Path(__file__).resolve().parent.parent
    load_dotenv(here / ".env")
    load_dotenv(here / "retrievers" / ".env")
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is not set (backend/.env).")
    sys.path.insert(0, str(here / "retrievers"))
    from llm_utils import make_gemini_client
    return make_gemini_client(key)


def baseline(args):
    import json
    import re
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "retrievers"))
    from config import MODEL_NAME

    client = _gemini_client()
    queries = read_queries(args.queries)
    rows = []
    for number, query in enumerate(queries, 1):
        print(f"[{number}/{len(queries)}] {query}")
        raw = ""
        try:
            response = client.models.generate_content(
                model=args.model or MODEL_NAME,
                contents=BASELINE_PROMPT.format(query=query),
                config={"temperature": 0.0, "seed": 42, "max_output_tokens": 256},
            )
            raw = (getattr(response, "text", "") or "").strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            data = json.loads(match.group(0)) if match else {}
        except Exception as error:
            print(f"    failed: {error}")
            data = {}
        value = _first_number(data.get("value"))
        rows.append({
            "query": query,
            "baseline_value": "" if value is None else value,
            "baseline_paper": data.get("paper") or "",
            "raw_answer": " ".join(raw.split())[:400],
        })
        print(f"    {rows[-1]['baseline_value'] or 'no answer'}")
        time.sleep(1)

    with open(args.out, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["query", "baseline_value", "baseline_paper", "raw_answer"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nWrote {len(rows)} rows to {args.out}")


def read_queries(path):
    return [
        line.strip()
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]


def judge(answer_values, published, tolerance):
    """correct / wrong / no answer, for one question."""
    values = [v for v in answer_values if v is not None]
    if not values:
        return "no answer"
    return "correct" if any(abs(v - published) <= tolerance for v in values) else "wrong"


def compare(args):
    expected = [
        row for row in read_csv(args.expected)
        if (row.get("published_value") or "").strip()
    ]
    if not expected:
        sys.exit("expected.csv has no published_value filled in.")
    base = {row["query"]: row for row in read_csv(args.baseline)} if args.baseline else {}

    rows = []
    for number, item in enumerate(expected, 1):
        query = item["query"]
        published = _first_number(item["published_value"])
        print(f"[{number}/{len(expected)}] {query} (published {published})")

        try:
            result = run_query(args.api, query)
            claims = result.get("claims") or []
            system_values = [_first_number(c.get("reported_value")) for c in claims]
            confidence = (result.get("confidence") or {}).get("confidence_level", "")
        except Exception as error:
            print(f"    system failed: {error}")
            system_values, confidence = [], "error"

        base_value = _first_number((base.get(query) or {}).get("baseline_value"))
        rows.append({
            "query": query,
            "published": published,
            "system_values": ", ".join(f"{v:g}" for v in system_values if v is not None),
            "system": judge(system_values, published, args.tolerance),
            "confidence": confidence,
            "baseline_value": "" if base_value is None else f"{base_value:g}",
            "baseline": judge([base_value], published, args.tolerance) if base else "not run",
        })
        print(f"    system: {rows[-1]['system']}   baseline: {rows[-1]['baseline']}")

    def tally(key):
        total = len(rows)
        counts = {name: sum(1 for r in rows if r[key] == name) for name in ("correct", "wrong", "no answer")}
        low, high = wilson(counts["correct"], total)
        return counts, total, low, high

    lines = [
        "# ResearchClaimAI vs plain LLM",
        "",
        f"Questions: {len(rows)}. A value counts as correct within {args.tolerance} of the published value.",
        "",
        "| System | Correct | Wrong | No answer | Correct rate (95% interval) |",
        "|---|---|---|---|---|",
    ]
    for key, label in (("system", "ResearchClaimAI"), ("baseline", "Plain LLM (no retrieval)")):
        if key == "baseline" and not base:
            continue
        counts, total, low, high = tally(key)
        lines.append(
            f"| {label} | {counts['correct']} | {counts['wrong']} | {counts['no answer']} | "
            f"{pct(counts['correct'] / total)} ({pct(low)} to {pct(high)}) |"
        )
    lines += [
        "",
        "A wrong answer is worse than no answer: it looks like a fact.",
        "",
        "| Question | Published | ResearchClaimAI | Confidence | Plain LLM |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['query']} | {r['published']:g} | {r['system_values'] or '-'} ({r['system']}) | "
            f"{r['confidence']} | {r['baseline_value'] or '-'} ({r['baseline']}) |"
        )

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:9]))
    print(f"\nWrote {args.out}")


# ------------------------------------------------------------------
# score
# ------------------------------------------------------------------

def wilson(successes, total, z=1.96):
    """95% confidence interval for a proportion (honest for small samples)."""
    if total == 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def pct(x):
    return f"{100 * x:.1f}%"


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def score(args):
    rows = read_csv(args.labels)
    missed = read_csv(args.missed) if args.missed and Path(args.missed).exists() else []

    labelled, blank, unclear = [], 0, 0
    for row in rows:
        answer = (row.get("human_correct") or "").strip().lower()
        if answer in ("yes", "y"):
            row["_ok"] = True
            labelled.append(row)
        elif answer in ("no", "n"):
            row["_ok"] = False
            labelled.append(row)
        elif answer == "":
            blank += 1
        else:
            unclear += 1

    if not labelled:
        sys.exit("No rows have been labelled yet. Fill in human_correct with yes or no.")

    correct = sum(1 for r in labelled if r["_ok"])
    total = len(labelled)
    low, high = wilson(correct, total)

    lines = []
    out = lines.append
    out("# Evaluation report\n")
    out(f"Claims labelled by a person: **{total}** "
        f"({blank} blank rows skipped, {unclear} unclear answers skipped)\n")

    out("## Extraction precision\n")
    out("Of the claims the system extracted, how many the paper really reports.\n")
    out(f"- Correct: {correct} of {total}")
    out(f"- **Precision: {pct(correct / total)}** (95% interval {pct(low)} to {pct(high)})\n")

    if missed:
        found = correct
        missed_n = len(missed)
        recall = found / (found + missed_n)
        rl, rh = wilson(found, found + missed_n)
        out("## Extraction recall\n")
        out("Of the results a person found in the papers, how many the system also extracted. "
            "Only the results the person recorded in the missed file count as missed, so if the "
            "person did not read every table, the true recall is lower than this figure.\n")
        out(f"- Extracted correctly: {found}; missed: {missed_n}")
        out(f"- **Recall: {pct(recall)}** (95% interval {pct(rl)} to {pct(rh)})")
        f1 = 2 * (correct / total) * recall / ((correct / total) + recall) if correct else 0.0
        out(f"- F1: {pct(f1)}\n")
    else:
        out("## Extraction recall\n")
        out("Not measured: no missed.csv was given.\n")

    out("## Does the verification step agree with the person?\n")
    out("| System verdict | Person says correct | Person says wrong |")
    out("|---|---|---|")
    for verdict in ("Found in paper", "Weak match", "Not found in paper"):
        yes = sum(1 for r in labelled if r["system_verdict"] == verdict and r["_ok"])
        no = sum(1 for r in labelled if r["system_verdict"] == verdict and not r["_ok"])
        out(f"| {verdict} | {yes} | {no} |")
    out("")

    wrong = [r for r in labelled if not r["_ok"]]
    right = [r for r in labelled if r["_ok"]]
    if right:
        ok = sum(1 for r in right if r["system_verdict"] == "Found in paper")
        out(f"- Correct claims marked 'Found in paper': {ok} of {len(right)} ({pct(ok / len(right))})")
    if wrong:
        caught = sum(1 for r in wrong if r["system_verdict"] != "Found in paper")
        out(f"- Wrong claims NOT marked 'Found in paper' (caught): {caught} of {len(wrong)} ({pct(caught / len(wrong))})")
    else:
        out("- No wrong claims were recorded, so the catch rate cannot be measured.")
    out("")

    def mean(rows_, key):
        values = []
        for r in rows_:
            try:
                values.append(float(r[key]))
            except (TypeError, ValueError, KeyError):
                pass
        return sum(values) / len(values) if values else None

    out("## Scores on correct and wrong claims\n")
    out("| | Verification score | Evidence strength |")
    out("|---|---|---|")
    for name, group in (("Correct claims", right), ("Wrong claims", wrong)):
        v, e = mean(group, "verification_score"), mean(group, "evidence_strength")
        out(f"| {name} (n={len(group)}) | {'-' if v is None else f'{v:.1f}'} | {'-' if e is None else f'{e:.1f}'} |")
    out("")

    by_query = defaultdict(lambda: [0, 0])
    for r in labelled:
        by_query[r["query"]][1] += 1
        by_query[r["query"]][0] += int(r["_ok"])
    out("## By question\n")
    out("| Question | Correct | Labelled |")
    out("|---|---|---|")
    for query, (ok, n) in by_query.items():
        out(f"| {query} | {ok} | {n} |")
    out("")

    out("## Limits\n")
    out("- Labels come from one or more people reading the papers; say who labelled and how "
        "disagreements were settled when you report these numbers.")
    out("- Small samples give wide intervals; report the interval, not just the percentage.")
    report = "\n".join(lines)
    Path(args.out).write_text(report, encoding="utf-8")
    print(report)
    print(f"\nSaved to {args.out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("collect", help="run questions and write the labelling sheet")
    c.add_argument("--queries", required=True)
    c.add_argument("--out", default="evaluation/labels.csv")
    c.add_argument("--api", default="http://localhost:8000")
    c.set_defaults(func=collect)

    s = sub.add_parser("score", help="score a labelled sheet")
    s.add_argument("--labels", required=True)
    s.add_argument("--missed", default="")
    s.add_argument("--out", default="evaluation/report.md")
    s.set_defaults(func=score)

    b = sub.add_parser("baseline", help="ask a plain LLM each question (no retrieval)")
    b.add_argument("--queries", required=True)
    b.add_argument("--out", default="evaluation/baseline.csv")
    b.add_argument("--model", default="")
    b.set_defaults(func=baseline)

    m = sub.add_parser("compare", help="compare the system and the baseline with published values")
    m.add_argument("--expected", required=True)
    m.add_argument("--baseline", default="")
    m.add_argument("--api", default="http://localhost:8000")
    m.add_argument("--tolerance", type=float, default=0.05)
    m.add_argument("--out", default="evaluation/comparison.md")
    m.set_defaults(func=compare)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
