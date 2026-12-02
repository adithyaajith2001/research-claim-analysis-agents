"""
Skeptic Agent.

Reviews one claim and its evidence the way a careful reviewer would, and
returns concrete concerns with reasons.

Two modes:
- LLM review (default when a Gemini client is available): the model answers
  five fixed questions about the claim (see SKEPTIC_CHECKS). Each answer is
  "ok", "concern" or "unclear" with a short reason.
- Keyword review (fallback, no client or the call fails): looks for hedging
  and contradicting words, matched as whole words.

The output keeps the original structure (contradicting / uncertain / neutral
evidence lists with a 0-1 contradiction_score per item), so the pipeline's
calculate_skeptic_score works unchanged. New fields: "method", "checks",
"concerns".
"""

import json
import re
from typing import Dict, List, Optional


# Each check: key, question asked to the model, weight when it is a concern.
SKEPTIC_CHECKS = [
    (
        "setting_stated",
        "Is the evaluation setting stated (for example 5-shot, 0-shot, "
        "chain-of-thought, pass@1)? A missing setting is a concern.",
        0.20,
    ),
    (
        "headline_score",
        "Is the number the benchmark's overall (headline) score, not a "
        "sub-task, subset or derived figure? A sub-score is a concern.",
        0.25,
    ),
    (
        "own_result",
        "Is the number the paper's own measurement, rather than a figure "
        "quoted from another paper or leaderboard? A quoted figure is a concern.",
        0.20,
    ),
    (
        "right_model",
        "Does the evidence tie the number to exactly the model named in the "
        "claim (same size and version)? A different size/version is a concern.",
        0.25,
    ),
    (
        "no_hedging",
        "Is the result stated without hedging, caveats or contradicting "
        "statements in the evidence? Hedging or contradiction is a concern.",
        0.10,
    ),
]

UNCLEAR_FACTOR = 0.4  # an "unclear" answer counts as 40% of a concern


SKEPTIC_PROMPT = """You are the Skeptic Agent in a research-claim auditing
system. Your job is to look for reasons NOT to trust a numeric benchmark
claim, using only the evidence given. Do not invent problems: if the
evidence clearly answers a question, the answer is "ok".

CLAIM: {claim}
MODEL: {model}
BENCHMARK: {benchmark}
REPORTED VALUE: {value}
EVALUATION SETTING (as extracted): {setting}

EVIDENCE:
<EVIDENCE>
{evidence}
</EVIDENCE>

Answer each question with "ok", "concern" or "unclear" and one short reason
that points at the evidence.

{questions}

Return ONLY one JSON object:
{{
  "checks": {{
{json_keys}
  }}
}}
"""


# Whole-word patterns; the old version matched "not" inside "another".
KEYWORD_PATTERNS = [
    ("not", r"\bnot\b"),
    ("no evidence", r"\bno evidence\b"),
    ("unlikely", r"\bunlikely\b"),
    ("fails", r"\bfail(?:s|ed)?\b"),
    ("contradicts", r"\bcontradict(?:s|ory)?\b"),
    ("however", r"\bhowever\b"),
    ("but", r"\bbut\b"),
    ("although", r"\balthough\b"),
    ("inconsistent", r"\binconsistent\b"),
    ("disputed", r"\bdisputed\b"),
    ("uncertain", r"\buncertain\b"),
    ("limited evidence", r"\blimited evidence\b"),
    ("insufficient evidence", r"\binsufficient evidence\b"),
]


def _classify(score: float) -> str:
    if score >= 0.45:
        return "contradicting"
    if score >= 0.15:
        return "uncertain"
    return "neutral"


def _parse_json(text: str) -> Optional[dict]:
    text = re.sub(r"```(?:json)?", "", str(text or "")).replace("```", "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def score_checks(checks: Dict[str, dict]) -> float:
    """Turn the five answers into a 0-1 doubt score (higher = more doubt)."""
    total = 0.0
    for key, _question, weight in SKEPTIC_CHECKS:
        verdict = str((checks.get(key) or {}).get("verdict", "")).lower()
        if verdict == "concern":
            total += weight
        elif verdict == "unclear":
            total += weight * UNCLEAR_FACTOR
    return round(min(max(total, 0.0), 1.0), 3)


def normalize_checks(raw: dict) -> Optional[Dict[str, dict]]:
    """Accept {"checks": {key: {"verdict","reason"}}} or {key: "ok"} forms."""
    if not isinstance(raw, dict):
        return None
    body = raw.get("checks", raw)
    if not isinstance(body, dict):
        return None

    checks = {}
    for key, _question, _weight in SKEPTIC_CHECKS:
        item = body.get(key)
        if isinstance(item, str):
            item = {"verdict": item, "reason": ""}
        if not isinstance(item, dict):
            item = {"verdict": "unclear", "reason": "No answer given."}
        verdict = str(item.get("verdict", "unclear")).strip().lower()
        if verdict not in ("ok", "concern", "unclear"):
            verdict = "unclear"
        checks[key] = {
            "verdict": verdict,
            "reason": str(item.get("reason", "")).strip()[:300],
        }
    return checks


class SkepticAgent:

    def __init__(self, client=None, model_name: Optional[str] = None):
        self.client = client
        self.model_name = model_name
        self.contradiction_keywords = KEYWORD_PATTERNS

    # ---------------- keyword fallback ----------------

    def _keyword_review(self, claim: str, evidence_list: List[Dict]) -> Dict:
        results = []
        for evidence in evidence_list:
            text = evidence.get("text", "") or ""
            text_lower = text.lower()
            matched = [
                label
                for label, pattern in KEYWORD_PATTERNS
                if re.search(pattern, text_lower)
            ]
            score = round(min(len(matched) * 0.15, 1.0), 3)
            results.append({
                "paper_id": evidence.get("paper_id", "unknown"),
                "classification": _classify(score),
                "contradiction_score": score,
                "matched_keywords": matched,
                "evidence": text,
            })
        return self._package(claim, results, method="keywords")

    # ---------------- LLM review ----------------

    def _llm_review(
        self,
        claim: str,
        evidence_list: List[Dict],
        claim_fields: Dict,
        client,
    ) -> Optional[Dict]:
        from config import MODEL_NAME, MAX_OUTPUT_TOKENS_SCORING
        from llm_utils import call_with_retry

        evidence_text = "\n---\n".join(
            str(item.get("text", "")) for item in evidence_list
        )[:6000]

        questions = "\n".join(
            f"{index}. {key}: {question}"
            for index, (key, question, _w) in enumerate(SKEPTIC_CHECKS, 1)
        )
        json_keys = ",\n".join(
            f'    "{key}": {{"verdict": "ok|concern|unclear", "reason": "..."}}'
            for key, _q, _w in SKEPTIC_CHECKS
        )
        prompt = SKEPTIC_PROMPT.format(
            claim=claim,
            model=claim_fields.get("model_name") or "not stated",
            benchmark=claim_fields.get("benchmark_name") or "not stated",
            value=claim_fields.get("reported_value") or "not stated",
            setting=claim_fields.get("evaluation_setting") or "not stated",
            evidence=evidence_text,
            questions=questions,
            json_keys=json_keys,
        )

        response = call_with_retry(
            client,
            self.model_name or MODEL_NAME,
            prompt,
            {
                "max_output_tokens": max(MAX_OUTPUT_TOKENS_SCORING, 700),
                "temperature": 0.0,
            },
        )
        checks = normalize_checks(_parse_json(getattr(response, "text", "")))
        if checks is None:
            return None

        doubt = score_checks(checks)
        concerns = [
            f"{key.replace('_', ' ')}: {item['reason'] or item['verdict']}"
            for key, item in checks.items()
            if item["verdict"] in ("concern", "unclear")
        ]

        # One review covers the whole evidence set; apply it to each item so
        # the per-item structure (and calculate_skeptic_score) is unchanged.
        results = [
            {
                "paper_id": evidence.get("paper_id", "unknown"),
                "classification": _classify(doubt),
                "contradiction_score": doubt,
                "matched_keywords": [],
                "evidence": evidence.get("text", ""),
            }
            for evidence in evidence_list
        ]
        packaged = self._package(claim, results, method="llm")
        packaged["checks"] = checks
        packaged["concerns"] = concerns
        return packaged

    # ---------------- public ----------------

    def analyze_evidence(
        self,
        claim: str,
        evidence_list: List[Dict],
        claim_fields: Optional[Dict] = None,
        client=None,
    ) -> Dict:
        client = client or self.client

        try:
            from config import MOCK_MODE
        except Exception:
            MOCK_MODE = False

        if client is not None and not MOCK_MODE and evidence_list:
            try:
                reviewed = self._llm_review(
                    claim, evidence_list, claim_fields or {}, client
                )
                if reviewed is not None:
                    return reviewed
                print("[warn] skeptic: could not parse model answer, using keywords")
            except Exception as error:
                # Cancellation must still stop the run.
                if error.__class__.__name__ == "AnalysisCancelled":
                    raise
                print(f"[warn] skeptic review failed ({error}); using keywords")

        return self._keyword_review(claim, evidence_list)

    @staticmethod
    def _package(claim: str, results: List[Dict], method: str) -> Dict:
        return {
            "claim": claim,
            "method": method,
            "total_evidence": len(results),
            "contradicting_evidence": [r for r in results if r["classification"] == "contradicting"],
            "uncertain_evidence": [r for r in results if r["classification"] == "uncertain"],
            "neutral_evidence": [r for r in results if r["classification"] == "neutral"],
            "checks": {},
            "concerns": [],
        }
