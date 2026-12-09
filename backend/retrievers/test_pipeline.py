"""
test_pipeline.py

WHAT:
Runs the complete ResearchClaimAI agent pipeline end-to-end.

Pipeline

Retrieval
    ↓
Claim Extraction
    ↓
Evidence Strength Scoring
    ↓
Evidence Verification
    ↓
Skeptic Review
    ↓
Store Results
    ↓
Contradiction Detection
    ↓
Confidence Aggregation
    ↓
Print Final Analysis

This file is currently used as the backend integration test runner.
After this pipeline works correctly, the same orchestration will be exposed
through FastAPI and then consumed by the React frontend.
"""

from cancel import check_cancelled
import os
import re
import sys
import time

# ============================================================
# ENSURE THIS SCRIPT USES THE CURRENT BACKEND PROJECT
# ============================================================
# test_pipeline.py is inside backend/retrievers/. When executed
# directly as a script, Python may put backend/retrievers/ first
# on sys.path and can resolve project packages from another copy
# of the project. Force this file's own backend directory to the
# front of sys.path before importing any project modules.
BACKEND_DIR = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)
    )
)

if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
else:
    sys.path.remove(BACKEND_DIR)
    sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv

load_dotenv()

from config import MOCK_MODE

# ============================================================
# GEMINI CLIENT
# ============================================================

api_key = os.environ.get("GEMINI_API_KEY")
client = None

if MOCK_MODE:
    print(
        "[info] MOCK_MODE is ON - deterministic responses will be used."
    )
else:
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY not found - check your .env file."
        )

    from llm_utils import make_gemini_client

    client = make_gemini_client(api_key)


# ============================================================
# DATABASE
# ============================================================

from db_schema import (
    get_session,
    upsert_paper,
    insert_claim_with_evidence,
    update_claim_score,
    Evidence,
)

# ============================================================
# EXISTING AGENTS
# ============================================================

from claim_extraction_agent import extract_claims_from_text
from evidence_strength_agent import score_claim

# ============================================================
# NEW AGENTS
# ============================================================

from agents.evidence_verification.agent import (
    EvidenceVerificationAgent,
)

from agents.skeptic.agent import (
    SkepticAgent,
)

# ============================================================
# CONTRADICTION AGENT
# ============================================================

from contradiction_agent import (
    detect_all_contradictions,
    store_contradictions,
)

# ============================================================
# CONFIDENCE AGGREGATION
# ============================================================

from confidence_scoring import calculate_confidence, is_corroborated
from query_model import extract_query_models, claim_matches_any


# ============================================================
# INITIALIZE NEW AGENTS
# ============================================================

evidence_verification_agent = EvidenceVerificationAgent()
skeptic_agent = SkepticAgent()

# Import-resolution diagnostic. This confirms the regression test and
# live pipeline are using the same evidence-verification module.
try:
    import inspect

    _evidence_agent_source = inspect.getfile(
        EvidenceVerificationAgent
    )

    print(
        "[info] EvidenceVerificationAgent loaded from: "
        f"{_evidence_agent_source}"
    )

except (OSError, TypeError):
    pass


# ============================================================
# RETRIEVAL
# ============================================================

def get_papers_from_retrieval(
    query: str,
    max_results: int = 10
):
    """
    Uses the existing retrieval adapter.

    The adapter normalizes papers into the structure required by
    the downstream pipeline.
    """

    from retrieval_adapter import (
        get_pipeline_ready_papers
    )

    return get_pipeline_ready_papers(
        query,
        max_results=max_results
    )


# ============================================================
# OPTIONAL LOCAL TEST PAPERS
# ============================================================

def get_test_papers_stub():
    """
    Deterministic local papers for offline testing.
    """

    return [

        {
            "id": "2401.00001",

            "title":
                "Scaling Instruction Tuning for Reasoning Benchmarks",

            "authors":
                "A. Author, B. Coauthor",

            "year":
                2024,

            "source":
                "arXiv",

            "abstract":
                (
                    "We evaluate our new instruction-tuned model "
                    "across standard benchmarks. "
                    "Our model achieves 86.4% on MMLU, "
                    "substantially outperforming prior open-weight "
                    "baselines. "
                    "On GSM8K, the model solves 91.2% of problems "
                    "correctly. "
                    "We release our code and evaluation scripts "
                    "publicly."
                ),

            "full_text":
                (
                    "Abstract: We evaluate our new instruction-tuned "
                    "model across standard benchmarks. "
                    "Our model achieves 86.4% on MMLU, "
                    "substantially outperforming prior open-weight "
                    "baselines. "
                    "On GSM8K, the model solves 91.2% of problems "
                    "correctly. "
                    "We release our code and evaluation scripts "
                    "publicly."
                ),
        },

        {
            "id":
                "2402.00002",

            "title":
                "A Contrasting Evaluation of Instruction-Tuned Models",

            "authors":
                "C. Researcher",

            "year":
                2024,

            "source":
                "arXiv",

            "abstract":
                (
                    "We independently re-evaluate several public "
                    "models. "
                    "We find the model from prior work achieves only "
                    "79.5% on MMLU under our stricter evaluation "
                    "protocol, notably lower than originally reported. "
                    "On GSM8K we measure 91.0% accuracy, consistent "
                    "with prior claims."
                ),

            "full_text":
                (
                    "Abstract: We independently re-evaluate several "
                    "public models. "
                    "We find the model from prior work achieves only "
                    "79.5% on MMLU under our stricter evaluation "
                    "protocol, notably lower than originally reported. "
                    "On GSM8K we measure 91.0% accuracy, consistent "
                    "with prior claims."
                ),
        },
    ]


# ============================================================
# TEST CONFIGURATION
# ============================================================

USE_LIVE_RETRIEVAL = True

LIVE_QUERY = (
    "Llama 3 herd of models"
)

# ============================================================
# DEVELOPMENT DATABASE RESET
# ============================================================
# The contradiction detector reads claims stored in SQLite.
# For reproducible testing, this file uses an explicit database path
# next to test_pipeline.py instead of relying on the current working
# directory. This prevents stale claims from another folder/run from
# contaminating the contradiction test.

RESET_DATABASE_ON_RUN = os.getenv(
    "RESET_DATABASE_ON_RUN",
    "true"
).lower() in {"1", "true", "yes"}

BASE_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

PIPELINE_DB_PATH = os.path.join(
    BASE_DIR,
    "claims_audit.db"
)

REGRESSION_DB_PATH = os.path.join(
    BASE_DIR,
    "claims_audit_regression.db"
)


def _sqlite_url(db_path: str) -> str:
    """Build a portable absolute SQLite URL for Windows/Linux/macOS."""
    absolute_path = os.path.abspath(db_path)
    return "sqlite:///" + absolute_path.replace("\\", "/")


def _remove_sqlite_database(db_path: str, label: str = "database") -> None:
    """Remove an SQLite DB and its WAL/SHM sidecar files if present."""
    for path in (
        db_path,
        f"{db_path}-wal",
        f"{db_path}-shm",
    ):
        if os.path.exists(path):
            try:
                os.remove(path)
                print(
                    f"[info] Removed previous {label} file: {path}"
                )
            except PermissionError:
                print(
                    f"[warning] Could not remove {label} file because it is in use: {path}"
                )


def reset_test_database():
    """Remove the main pipeline SQLite database before a development run."""
    if RESET_DATABASE_ON_RUN:
        _remove_sqlite_database(
            PIPELINE_DB_PATH,
            label="pipeline database"
        )


def get_pipeline_session():
    """Open the pipeline DB at the same absolute path used by reset_test_database()."""
    return get_session(
        db_url=_sqlite_url(PIPELINE_DB_PATH)
    )


def get_regression_session():
    """Open the isolated DB used only by the contradiction regression test."""
    return get_session(
        db_url=_sqlite_url(REGRESSION_DB_PATH)
    )


# ============================================================
# SCORE HELPERS
# ============================================================

def calculate_verification_score(
    verification_result: dict
) -> float:
    """
    Converts per-evidence verification scores into the pipeline's
    0 - 10 verification score.

    EvidenceVerificationAgent now returns a structured
    `verification_score` for each evidence item.  The older
    `similarity_score` field is retained only as a lexical/diagnostic
    signal and is used as a fallback for backwards compatibility.
    """

    all_results = (
        verification_result.get(
            "supporting_evidence", []
        )
        + verification_result.get(
            "weak_evidence", []
        )
        + verification_result.get(
            "unrelated_evidence", []
        )
    )

    if not all_results:
        return 0.0

    scores = []

    for item in all_results:
        if "verification_score" in item:
            try:
                scores.append(
                    float(item["verification_score"])
                )
                continue
            except (TypeError, ValueError):
                pass

        # Backwards-compatible fallback for results produced by the
        # previous TF-IDF-only verifier.
        try:
            scores.append(
                float(item.get("similarity_score", 0)) * 10
            )
        except (TypeError, ValueError):
            scores.append(0.0)

    average_verification_score = (
        sum(scores) / len(scores)
    )

    return round(
        min(max(average_verification_score, 0), 10),
        2
    )


def calculate_skeptic_score(
    skeptic_result: dict
) -> float:
    """
    Converts the Skeptic Agent's contradiction score into a
    confidence-oriented 0 - 10 score.

    A higher contradiction score means stronger skeptical/
    contradictory signals, so it is inverted here.
    """

    all_results = (
        skeptic_result.get(
            "contradicting_evidence", []
        )
        + skeptic_result.get(
            "uncertain_evidence", []
        )
        + skeptic_result.get(
            "neutral_evidence", []
        )
    )

    if not all_results:
        return 0.0

    average_contradiction = sum(
        float(item.get("contradiction_score", 0))
        for item in all_results
    ) / len(all_results)

    skeptic_score = (
        1.0 - min(
            max(average_contradiction, 0),
            1
        )
    ) * 10

    return round(
        min(max(skeptic_score, 0), 10),
        2
    )


# Score each comparison pair contributes, by evidence-weighted severity.
PAIR_SCORES = {
    "Agrees": 10.0,
    "Low": 6.0,      # a contradiction where one side's evidence is weak
    "Medium": 3.0,
    "High": 0.0,
}

STRONG_EVIDENCE = 7.0
WEAK_EVIDENCE = 5.0


def evidence_weighted_severity(
    relation_type: str,
    severity: str,
    strength_a,
    strength_b,
) -> str:
    """
    FR8: how much a contradiction matters depends on how strong the evidence
    on each side is.

    - Both sides strong (7+): a Medium gap is raised to High.
    - Either side weak (under 5): the severity is lowered one level.
    Agreements are returned unchanged.
    """
    if relation_type != "Contradicts":
        return "Agrees" if relation_type == "Agrees" else severity

    try:
        a, b = float(strength_a), float(strength_b)
    except (TypeError, ValueError):
        return severity

    if min(a, b) < WEAK_EVIDENCE:
        return {"High": "Medium", "Medium": "Low"}.get(severity, severity)
    if a >= STRONG_EVIDENCE and b >= STRONG_EVIDENCE and severity == "Medium":
        return "High"
    return severity


def apply_evidence_weights(
    contradiction_results: list,
    claim_results: list,
) -> list:
    """Add evidence_weight and evidence_weighted_severity to every pair."""
    strength = {
        item.get("claim_id"): item.get("evidence_strength_score")
        for item in claim_results or []
    }
    for pair in contradiction_results or []:
        a = strength.get(pair.get("claim_a_id"))
        b = strength.get(pair.get("claim_b_id"))
        known = [float(x) for x in (a, b) if isinstance(x, (int, float))]
        pair["evidence_strength_a"] = a
        pair["evidence_strength_b"] = b
        pair["evidence_weight"] = round(sum(known) / len(known), 2) if known else 5.0
        pair["evidence_weighted_severity"] = evidence_weighted_severity(
            pair.get("relation_type"), pair.get("severity"), a, b
        )
    return contradiction_results


def calculate_contradiction_confidence(
    contradiction_results: list
) -> float:
    """
    Converts cross-paper comparisons into a 0 - 10 score.
    Higher score = the papers agree more.

    Each pair scores by its evidence-weighted severity (PAIR_SCORES), and
    pairs backed by stronger evidence count more (weight = the average
    evidence strength of its two claims). Pairs without weights count
    equally, so older callers get the plain agreement rate.

    When no comparable pairs exist, the score is 5.0 (neutral): there is
    nothing to compare.
    """

    if not contradiction_results:
        return 5.0

    total_weight = 0.0
    total = 0.0
    for item in contradiction_results:
        if item.get("relation_type") == "Agrees":
            key = "Agrees"
        else:
            key = item.get("evidence_weighted_severity") or item.get("severity") or "High"
            if key == "Agrees":
                key = "Agrees"
        pair_score = PAIR_SCORES.get(key, 0.0)
        weight = float(item.get("evidence_weight") or 5.0)
        total += pair_score * weight
        total_weight += weight

    return round(total / total_weight, 2) if total_weight else 5.0


# ============================================================
# EVIDENCE VERIFICATION REGRESSION TEST
# ============================================================

def run_evidence_verification_regression_test() -> dict:
    """
    Regression tests for structured evidence verification.

    The exact table evidence must score highly even when raw TF-IDF
    similarity is only moderate.  Mismatched and unrelated evidence
    must not be classified as supporting.
    """

    print()
    print("=" * 70)
    print("EVIDENCE VERIFICATION REGRESSION TEST")
    print("=" * 70)

    agent = EvidenceVerificationAgent()

    exact_table_claim = (
        "Nemotron-Mini-4B-Instruct achieves 56.8 on MMLU "
        "in the 0-shot setting."
    )

    exact_table_evidence = (
        "Header:\n"
        "Model | MMLU (0-shot) | MMLU-Pro (0-shot) | "
        "Mobile-MMLU (0-shot) | Mobile-MMLU-Pro (0-shot)\n\n"
        "Row:\n"
        "Nemotron-Mini-4B-Instruct | 56.8 | 18.1 | 35.1 | 30.8"
    )

    unrelated_evidence = (
        "The paper discusses image classification training costs "
        "and dataset construction."
    )

    wrong_model_evidence = (
        "Header:\n"
        "Model | MMLU (0-shot)\n\n"
        "Row:\n"
        "DifferentModel | 56.8"
    )

    exact_result = agent.verify_evidence(
        claim=exact_table_claim,
        evidence_list=[
            {
                "paper_id": "REGRESSION-EVIDENCE-EXACT",
                "text": exact_table_evidence,
            }
        ],
    )

    unrelated_result = agent.verify_evidence(
        claim=exact_table_claim,
        evidence_list=[
            {
                "paper_id": "REGRESSION-EVIDENCE-UNRELATED",
                "text": unrelated_evidence,
            }
        ],
    )

    wrong_model_result = agent.verify_evidence(
        claim=exact_table_claim,
        evidence_list=[
            {
                "paper_id": "REGRESSION-EVIDENCE-WRONG-MODEL",
                "text": wrong_model_evidence,
            }
        ],
    )

    exact_item = exact_result["evidence_results"][0]
    unrelated_item = unrelated_result["evidence_results"][0]
    wrong_model_item = wrong_model_result["evidence_results"][0]

    exact_score = calculate_verification_score(exact_result)
    unrelated_score = calculate_verification_score(unrelated_result)
    wrong_model_score = calculate_verification_score(wrong_model_result)

    if exact_score < 8.5:
        raise AssertionError(
            "Exact structured table evidence should score at least 8.5/10, "
            f"got {exact_score}."
        )

    if exact_item["classification"] != "supporting":
        raise AssertionError(
            "Exact structured table evidence must be classified as supporting, "
            f"got {exact_item['classification']!r}."
        )

    if unrelated_item["classification"] == "supporting":
        raise AssertionError(
            "Unrelated evidence must not be classified as supporting."
        )

    if wrong_model_item["classification"] == "supporting":
        raise AssertionError(
            "Evidence for a different model must not be classified as supporting."
        )

    print()
    print("✅ EVIDENCE VERIFICATION REGRESSION TEST PASSED")
    print()
    print("Exact table evidence:")
    print(f"  TF-IDF similarity : {exact_item['similarity_score']}")
    print(f"  Structured score  : {exact_item['structured_match_score']}")
    print(f"  Verification      : {exact_score}/10")
    print(f"  Classification    : {exact_item['classification']}")

    print()
    print("Wrong-model evidence:")
    print(f"  Verification      : {wrong_model_score}/10")
    print(f"  Classification    : {wrong_model_item['classification']}")

    print()
    print("Unrelated evidence:")
    print(f"  Verification      : {unrelated_score}/10")
    print(f"  Classification    : {unrelated_item['classification']}")
    print("=" * 70)

    return {
        "passed": True,
        "exact_table_score": exact_score,
        "wrong_model_score": wrong_model_score,
        "unrelated_score": unrelated_score,
        "exact_classification": exact_item["classification"],
        "wrong_model_classification": wrong_model_item["classification"],
        "unrelated_classification": unrelated_item["classification"],
    }


# ============================================================
# CONTRADICTION REGRESSION TEST
# ============================================================

def run_contradiction_regression_test() -> dict:
    """
    Self-contained regression test for contradiction detection.

    Two synthetic papers report the SAME:
        - model
        - benchmark
        - value_type
        - metric
        - evaluation setting

    but DIFFERENT values.

    Expected behavior:
        exactly one cross-paper comparison pair
        relation_type = "Contradicts"
        value_diff = 6.9

    The test uses a separate SQLite database so it cannot contaminate
    live pipeline data.
    """

    print()
    print("=" * 70)
    print("CONTRADICTION REGRESSION TEST")
    print("=" * 70)

    _remove_sqlite_database(
        REGRESSION_DB_PATH,
        label="regression database"
    )

    session = get_regression_session()

    try:
        # --------------------------------------------------------
        # Synthetic papers
        # --------------------------------------------------------
        paper_a = {
            "id": "REGRESSION-PAPER-A",
            "title": "Synthetic Baseline Evaluation",
            "authors": "Regression Author A",
            "year": 2026,
            "source": "regression-test",
            "abstract": "Synthetic regression paper A.",
            "source_url": "https://example.invalid/regression-a",
        }

        paper_b = {
            "id": "REGRESSION-PAPER-B",
            "title": "Synthetic Independent Re-evaluation",
            "authors": "Regression Author B",
            "year": 2026,
            "source": "regression-test",
            "abstract": "Synthetic regression paper B.",
            "source_url": "https://example.invalid/regression-b",
        }

        upsert_paper(session, paper_a)
        upsert_paper(session, paper_b)

        # --------------------------------------------------------
        # Same model / benchmark / metric / setting; different values
        # --------------------------------------------------------
        claim_a = {
            "paper_id": paper_a["id"],
            "claim": (
                "TestModel-7B achieves 86.4% accuracy on MMLU "
                "in the 5-shot setting."
            ),
            "section": "Results",
            "claim_type": "performance_claim",
            "source_sentence": (
                "TestModel-7B achieves 86.4% accuracy on MMLU "
                "in the 5-shot setting."
            ),
            "benchmark_name": "MMLU",
            "reported_value": 86.4,
            "value_type": "absolute_accuracy",
        }

        claim_b = {
            "paper_id": paper_b["id"],
            "claim": (
                "TestModel-7B achieves 79.5% accuracy on MMLU "
                "in the 5-shot setting."
            ),
            "section": "Results",
            "claim_type": "performance_claim",
            "source_sentence": (
                "TestModel-7B achieves 79.5% accuracy on MMLU "
                "in the 5-shot setting."
            ),
            "benchmark_name": "MMLU",
            "reported_value": 79.5,
            "value_type": "absolute_accuracy",
        }

        claim_row_a = insert_claim_with_evidence(
            session,
            claim_a
        )

        claim_row_b = insert_claim_with_evidence(
            session,
            claim_b
        )

        session.commit()

        # --------------------------------------------------------
        # Run the actual contradiction agent
        # --------------------------------------------------------
        contradiction_results = detect_all_contradictions(
            session
        )

        # --------------------------------------------------------
        # Assertions
        # --------------------------------------------------------
        if len(contradiction_results) != 1:
            raise AssertionError(
                "Expected exactly 1 comparable cross-paper pair, "
                f"but found {len(contradiction_results)}."
            )

        result = contradiction_results[0]

        if result["claim_a_id"] not in {
            claim_row_a.id,
            claim_row_b.id,
        } or result["claim_b_id"] not in {
            claim_row_a.id,
            claim_row_b.id,
        }:
            raise AssertionError(
                "The detected pair does not contain the two synthetic claims."
            )

        if result["relation_type"] != "Contradicts":
            raise AssertionError(
                "Expected relation_type='Contradicts', "
                f"got {result['relation_type']!r}."
            )

        if result["value_diff"] != 6.9:
            raise AssertionError(
                "Expected value_diff=6.9, "
                f"got {result['value_diff']!r}."
            )

        if result["benchmark_name"].lower() != "mmlu":
            raise AssertionError(
                "Unexpected benchmark in regression result: "
                f"{result['benchmark_name']!r}."
            )

        if result["value_type"] != "absolute_accuracy":
            raise AssertionError(
                "Unexpected value_type in regression result: "
                f"{result['value_type']!r}."
            )

        if result["evaluation_setting"] != "5-shot":
            raise AssertionError(
                "Expected evaluation_setting='5-shot', "
                f"got {result['evaluation_setting']!r}."
            )

        if result["metric"] != "accuracy":
            raise AssertionError(
                "Expected metric='accuracy', "
                f"got {result['metric']!r}."
            )

        stored_rows = store_contradictions(
            session,
            contradiction_results
        )

        if len(stored_rows) != 1:
            raise AssertionError(
                "Expected exactly 1 contradiction row to be stored, "
                f"got {len(stored_rows)}."
            )

        # --------------------------------------------------------
        # Print the result in a dashboard-friendly format
        # --------------------------------------------------------
        print()
        print("✅ CONTRADICTION REGRESSION TEST PASSED")
        print()
        print("Expected / actual comparison:")
        print("  Paper A value       : 86.4")
        print("  Paper B value       : 79.5")
        print("  Benchmark           : MMLU")
        print("  Value type          : absolute_accuracy")
        print("  Evaluation setting  : 5-shot")
        print("  Metric              : accuracy")
        print("  Value difference    : 6.9")
        print(f"  Relation             : {result['relation_type']}")
        print(f"  Severity             : {result['severity']}")
        print(f"  Stored rows          : {len(stored_rows)}")
        print()
        print("Regression result object:")
        print(result)
        print()
        print(
            f"Regression database: {REGRESSION_DB_PATH}"
        )
        print("=" * 70)

        return {
            "passed": True,
            "expected_pairs": 1,
            "actual_pairs": len(contradiction_results),
            "stored_rows": len(stored_rows),
            "result": result,
        }

    finally:
        session.close()


# ============================================================
# MAIN PIPELINE
# ============================================================

def drop_repeated_claims(claims: list) -> list:
    """
    Remove the same result stated twice by one paper.

    A paper often gives a number in both a table and a sentence, so the
    extractor returns two claims with the same model, benchmark and value.
    Keep one (preferring the one that states its evaluation setting) so a
    single result is not counted twice.
    """
    def _norm(text):
        return re.sub(r"[^a-z0-9]", "", str(text or "").lower())

    groups = {}
    order = []

    for item in claims:
        try:
            value = round(float(item.get("reported_value")), 2)
        except (TypeError, ValueError):
            value = None

        key = (
            item.get("paper_id"),
            _norm(item.get("model_name")),
            _norm(item.get("benchmark_name")),
            value,
            _norm(item.get("evaluation_setting")) or None,
        )

        # Same result where only one copy states a setting: treat as one.
        loose = key[:4]
        match = None
        for known in order:
            if known[:4] == loose and (known[4] is None or key[4] is None or known[4] == key[4]):
                match = known
                break

        if match is None:
            order.append(key)
            groups[key] = item
            continue

        if value is None:
            order.append(key)
            groups[key] = item
            continue

        kept = groups[match]
        if not kept.get("evaluation_setting") and item.get("evaluation_setting"):
            groups[match] = item

    result = [groups[key] for key in order]

    if len(result) < len(claims):
        print(f"[dedupe] merged {len(claims) - len(result)} repeated claim(s)")

    return result


def run_pipeline(
    query: str = LIVE_QUERY,
    max_results: int = 8,
    progress_callback=None,
    papers_override=None,
    keep_query_filter=False,
):
    """
    papers_override: a ready list of paper dicts (for an uploaded PDF).
    When given, no search is made and every claim in the paper is kept,
    because there is no question to filter by.

    keep_query_filter: with papers_override, still keep only claims about the
    model and benchmark in the query (used by the follow-up search, which
    passes the papers it already has plus the new ones).
    """
    pipeline_start = time.perf_counter()

    def report(stage, percent, message):
        """Tell the caller (the API) what the pipeline is doing right now."""
        check_cancelled()  # a stop request ends the run here

        if progress_callback is None:
            return
        try:
            progress_callback(stage, percent, message)
        except Exception:
            pass  # progress reporting must never break the analysis

    if papers_override is None:
        report("retrieval", 3, "Searching arXiv, Semantic Scholar and CrossRef")
    else:
        report("retrieval", 3, "Reading the uploaded paper")

    # Start this development run with a clean database so
    # contradiction detection only sees the current run.
    reset_test_database()

    session = get_pipeline_session()

    # On Windows the database file often cannot be deleted while the server
    # still holds it open. If old rows survived, contradiction detection
    # would mix in claims from earlier questions, so empty every table too.
    if RESET_DATABASE_ON_RUN:
        from db_schema import Base as _Base

        try:
            for table in reversed(_Base.metadata.sorted_tables):
                session.execute(table.delete())
            session.commit()
        except Exception as error:
            session.rollback()
            print(f"[warning] Could not clear old rows: {error}")

    all_claim_results = []

    all_verification_scores = []
    all_skeptic_scores = []
    all_evidence_strength_scores = []

    try:

        # ====================================================
        # STEP 1: RETRIEVAL
        # ====================================================

        print()
        print("=" * 70)
        print("STEP 1: RETRIEVING PAPERS")
        print("=" * 70)

        stage_start = time.perf_counter()
        if papers_override is not None:
            papers = list(papers_override)
        else:
            papers = (
                get_papers_from_retrieval(
                    query,
                    max_results=max_results,
                )
                if USE_LIVE_RETRIEVAL
                else get_test_papers_stub()
            )
        print(f"[timing] Retrieval: {time.perf_counter() - stage_start:.2f}s")
        print(
            f"Papers retrieved: {len(papers)}"
        )

        report("retrieval", 15, f"Found {len(papers)} papers")

        # ====================================================
        # PRE-STEP: EXTRACT CLAIMS FROM ALL PAPERS IN PARALLEL
        # ====================================================
        # Claim extraction is slow (several Gemini calls per paper) and
        # network-bound, so papers are read at the same time instead of
        # one after another. Nothing here touches the database.

        # An uploaded paper has no question, so nothing is filtered out.
        filter_query = (
            ""
            if papers_override is not None and not keep_query_filter
            else query
        )
        query_models = extract_query_models(filter_query)
        from unified_retriever import UnifiedPaperRetriever
        _find_benchmarks = UnifiedPaperRetriever._find_query_benchmark_targets
        query_benchmark_names = list(_find_benchmarks(filter_query))
        query_benchmarks = {
            re.sub(r"[^a-z0-9]", "", name.lower())
            for name in _find_benchmarks(filter_query)
        }
        skipped_other_models = 0
        skipped_claims = []

        prefetched_claims = {}
        def _mentions_query_model(paper):
            if not query_models:
                return True
            blob = re.sub(
                r"[^a-z0-9]", "",
                " ".join([
                    str(paper.get("title") or ""),
                    str(paper.get("abstract") or ""),
                    str(paper.get("full_text") or ""),
                ]).lower()
            )
            def _mentioned(model_name):
                strict = re.sub(r"[^a-z0-9]", "", model_name.lower())
                if strict in blob:
                    return True
                # A paper may write "Gemma 2 ... 27B" in a table instead of
                # "Gemma 2 27B", so also accept the family/version and the
                # size both appearing in the text.
                tokens = re.findall(r"[a-z]+|\d+(?:\.\d+)?[a-z]?", model_name.lower())
                size = next((t for t in tokens if re.fullmatch(r"\d+(?:\.\d+)?b", t)), None)
                head = "".join(t for t in tokens if t != size)
                return bool(size and head and head in blob and size in blob)

            return any(_mentioned(m) for m in query_models)

        papers_with_text = []
        for paper in papers:
            if not (paper.get("full_text") or paper.get("abstract") or "").strip():
                continue
            if not _mentions_query_model(paper):
                # Never mentions the model asked about: skip the slow
                # Gemini extraction for this paper.
                print(f"[skip] {paper['title']} does not mention {query_models}")
                prefetched_claims[paper["id"]] = []
                continue
            papers_with_text.append(paper)

        if papers_with_text:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            def _extract_one(paper):
                text = paper.get("full_text") or paper.get("abstract") or ""
                started = time.perf_counter()
                claims_found = extract_claims_from_text(
                    paper_id=paper["id"],
                    text=text,
                    client=client,
                    focus_benchmarks=query_benchmark_names,
                    focus_models=query_models
                )
                print(
                    f"[timing] Claim extraction for paper "
                    f"{paper['id']}: {time.perf_counter() - started:.2f}s"
                )
                return claims_found

            finished = 0
            total_to_read = len(papers_with_text)

            with ThreadPoolExecutor(max_workers=3) as pool:
                future_to_paper = {
                    pool.submit(_extract_one, paper): paper
                    for paper in papers_with_text
                }

                for future in as_completed(future_to_paper):
                    paper = future_to_paper[future]
                    finished += 1

                    try:
                        prefetched_claims[paper["id"]] = future.result()
                    except Exception as error:
                        print(
                            f"[warning] Claim extraction failed for "
                            f"{paper['id']}: {error}"
                        )
                        prefetched_claims[paper["id"]] = []

                    report(
                        "extraction",
                        15 + int(45 * finished / total_to_read),
                        f"Read {finished} of {total_to_read} papers",
                    )

        # ====================================================
        # STEP 2: PROCESS EACH PAPER
        # ====================================================

        for paper_index, paper in enumerate(papers):
            report(
                "scoring",
                60 + int(25 * paper_index / max(len(papers), 1)),
                f"Checking claims from paper {paper_index + 1} of {len(papers)}",
            )

            print()
            print("=" * 70)
            print(
                f"PROCESSING PAPER: {paper['title']}"
            )
            print("=" * 70)

            # ------------------------------------------------
            # Store paper
            # ------------------------------------------------

            upsert_paper(
                session,
                paper
            )

            # ------------------------------------------------
            # Select best available text
            # ------------------------------------------------

            paper_text = (
                paper.get("full_text")
                or paper.get("abstract")
                or ""
            )

            if not paper_text.strip():
                print(
                    "[warning] No usable text found. "
                    "Skipping paper."
                )
                continue

            # =================================================
            # STEP 3: CLAIM EXTRACTION
            # =================================================

            print()
            print(
                "STEP 3: Extracting claims..."
            )

            stage_start = time.perf_counter()
            if paper["id"] in prefetched_claims:
                claims = prefetched_claims[paper["id"]]
            else:
                claims = extract_claims_from_text(
                    paper_id=paper["id"],
                    text=paper_text,
                    client=client,
                    focus_models=query_models
                )

            print(f"[timing] Claim extraction for this paper: {time.perf_counter() - stage_start:.2f}s")
            print(
                f"Claims extracted: {len(claims)}"
            )

            # Keep only claims about the model the question asks about.
            # This also saves time: unrelated claims are never scored.
            if query_models or query_benchmarks:
                kept_claims = [
                    item for item in claims
                    if claim_matches_any(
                        query_models,
                        item.get("model_name"),
                        item.get("claim", ""),
                    )
                    and (
                        not query_benchmarks
                        or re.sub(r"[^a-z0-9]", "", str(item.get("benchmark_name") or "").lower())
                        in query_benchmarks
                    )
                ]
                kept_ids = {id(item) for item in kept_claims}
                for item in claims:
                    if id(item) not in kept_ids:
                        skipped_claims.append({
                            "paper_title": paper.get("title"),
                            "claim": item.get("claim"),
                            "model_name": item.get("model_name"),
                            "benchmark": item.get("benchmark_name"),
                            "reported_value": item.get("reported_value"),
                            # True when the model is the one asked about but the
                            # benchmark is a different one (e.g. MMLU-Pro vs MMLU).
                            "same_model": bool(query_models) and claim_matches_any(
                                query_models,
                                item.get("model_name"),
                                item.get("claim", ""),
                            ),
                        })
                        print(
                            "[left out] "
                            f"model={item.get('model_name')!r} "
                            f"benchmark={item.get('benchmark_name')!r} "
                            f"value={item.get('reported_value')}"
                        )
                skipped_other_models += len(claims) - len(kept_claims)
                claims = drop_repeated_claims(kept_claims)
                print(
                    f"Claims about {', '.join(query_models)}: {len(claims)}"
                )

            # =================================================
            # PROCESS EACH CLAIM
            # =================================================

            for claim in claims:

                print()
                print("-" * 70)
                print(
                    f"CLAIM: {claim.get('claim')}"
                )
                print("\n" + "=" * 70)
                print("[PIPELINE CLAIM BEFORE DB INSERT]")
                print("Claim ID:", claim.get("claim"))
                print("Benchmark:", claim.get("benchmark_name"))
                print("Reported value:", claim.get("reported_value"))
                print("Evaluation setting:", claim.get("evaluation_setting"))
                print("Source sentence:")
                print(claim.get("source_sentence", "<NO SOURCE SENTENCE>"))
                print("=" * 70)
                # ---------------------------------------------
                # STEP 4: STORE CLAIM + EVIDENCE
                # ---------------------------------------------

                claim_row = insert_claim_with_evidence(
                    session,
                    claim
                )

                # The exact supporting sentence created by
                # the Claim Extraction Agent.
                evidence_text = (
                    claim.get(
                        "source_sentence",
                        ""
                    )
                    or ""
                )

                # =============================================
                # STEP 5: EVIDENCE VERIFICATION
                # =============================================

                evidence_list = [
                    {
                        "paper_id":
                            str(paper["id"]),

                        "text":
                            evidence_text
                    }
                ]

                # BUGFIX: pass the already-extracted, already-validated
                # structured fields through instead of making
                # EvidenceVerificationAgent re-derive model/benchmark/value
                # from the claim sentence's free-text wording via regex.
                # That regex only recognized present-tense phrasing like
                # "X achieves Y on Z"; real claims regularly come back as
                # "X achieved a Y score of Z", which silently failed every
                # extraction and scored every live claim ~0.25/10
                # "unrelated" no matter how good the evidence was.
                reported_value = claim.get("reported_value")
                claim_value = None
                if reported_value not in (None, ""):
                    try:
                        claim_value = float(reported_value)
                    except (TypeError, ValueError):
                        claim_value = None

                stage_start = time.perf_counter()
                verification_result = (
                    evidence_verification_agent.verify_evidence(
                        claim=claim["claim"],
                        evidence_list=evidence_list,
                        claim_model=claim.get("model_name"),
                        claim_benchmark=claim.get("benchmark_name"),
                        claim_value=claim_value,
                        claim_is_percent=(
                            claim.get("value_type") == "percentage"
                        ),
                        claim_setting=claim.get("evaluation_setting"),
                        claim_metric=claim.get("metric"),
                    )
                )

                print(f"[timing] Evidence verification: {time.perf_counter() - stage_start:.2f}s")
                verification_score = (
                    calculate_verification_score(
                        verification_result
                    )
                )

                all_verification_scores.append(
                    verification_score
                )

                print(
                    "Evidence Verification:"
                )

                print(
                    f"  Score: "
                    f"{verification_score}/10"
                )

                print(
                    f"  Supporting: "
                    f"{len(verification_result.get('supporting_evidence', []))}"
                )

                print(
                    f"  Weak: "
                    f"{len(verification_result.get('weak_evidence', []))}"
                )

                print(
                    f"  Unrelated: "
                    f"{len(verification_result.get('unrelated_evidence', []))}"
                )

                # =============================================
                # SAVE VERIFICATION SCORE
                # =============================================

                evidence_row = (
                    session.query(Evidence)
                    .filter(
                        Evidence.claim_id ==
                        claim_row.id
                    )
                    .first()
                )

                if evidence_row:

                    # reliability_score is stored on a 0-10
                    # scale for the dashboard/database.
                    evidence_row.reliability_score = (
                        verification_score
                    )

                    session.commit()

                # =============================================
                # STEP 6: SKEPTIC REVIEW
                # =============================================

                stage_start = time.perf_counter()
                skeptic_result = (
                    skeptic_agent.analyze_evidence(
                        claim=claim["claim"],
                        evidence_list=evidence_list,
                        claim_fields=claim,
                        client=client,
                    )
                )

                print(f"[timing] Skeptic review: {time.perf_counter() - stage_start:.2f}s")
                skeptic_score = (
                    calculate_skeptic_score(
                        skeptic_result
                    )
                )

                all_skeptic_scores.append(
                    skeptic_score
                )

                print(
                    "Skeptic Review:"
                )

                print(
                    f"  Score: "
                    f"{skeptic_score}/10"
                )

                print(
                    f"  Contradicting: "
                    f"{len(skeptic_result.get('contradicting_evidence', []))}"
                )

                print(
                    f"  Uncertain: "
                    f"{len(skeptic_result.get('uncertain_evidence', []))}"
                )

                print(
                    f"  Neutral: "
                    f"{len(skeptic_result.get('neutral_evidence', []))}"
                )

                # =============================================
                # STEP 7: EVIDENCE STRENGTH
                # =============================================

                stage_start = time.perf_counter()
                evidence_strength_score, reasoning = (
                    score_claim(
                        claim_row=claim_row,

                        evidence_text=evidence_text,

                        paper_context=(
                            paper.get("title", "")
                            + "\n"
                            + paper.get("abstract", "")
                        ),

                        client=client,

                        citation_count=(
                            paper.get(
                                "citation_count"
                            )
                        ),

                        verification_score=(
                            verification_score
                        ),
                    )
                )

                print(f"[timing] Evidence-strength scoring: {time.perf_counter() - stage_start:.2f}s")
                update_claim_score(
                    session=session,
                    claim_id=claim_row.id,
                    evidence_strength_score=(
                        evidence_strength_score
                    )
                )

                all_evidence_strength_scores.append(
                    evidence_strength_score
                )

                print(
                    "Evidence Strength:"
                )

                print(
                    f"  Score: "
                    f"{evidence_strength_score}/10"
                )

                if reasoning:
                    print(
                        f"  Reasoning: {reasoning}"
                    )

                # =============================================
                # SAVE CLAIM RESULT
                # =============================================

                all_claim_results.append({

                    "claim_id":
                        claim_row.id,

                    "paper_id":
                        str(paper["id"]),

                    "paper_title":
                        paper["title"],

                    "claim":
                        claim["claim"],

                    "benchmark":
                        claim.get(
                            "benchmark_name"
                        ),

                    "value_type":
                        claim.get(
                            "value_type"
                        ),

                    "model_name":
                        claim.get(
                            "model_name"
                        ),

                    "evaluation_setting":
                        claim.get(
                            "evaluation_setting"
                        ),

                    "reported_value":
                        claim.get(
                            "reported_value"
                        ),

                    "evidence_strength_score":
                        evidence_strength_score,

                    "evidence_strength_reasoning":
                        reasoning,

                    "verification_score":
                        verification_score,

                    "verification":
                        verification_result,

                    "skeptic_score":
                        skeptic_score,

                    "skeptic":
                        skeptic_result,

                })

        # ====================================================
        # STEP 8: CONTRADICTION DETECTION
        # ====================================================

        print()
        print("=" * 70)
        report("contradictions", 88, "Comparing claims across papers")
        print("STEP 8: DETECTING CONTRADICTIONS")
        print("=" * 70)

        stage_start = time.perf_counter()
        contradiction_results = (
            detect_all_contradictions(
                session
            )
        )

        print(f"[timing] Contradiction detection: {time.perf_counter() - stage_start:.2f}s")
        contradiction_rows = (
            store_contradictions(
                session,
                contradiction_results
            )
        )

        apply_evidence_weights(
            contradiction_results,
            all_claim_results,
        )

        contradiction_confidence = (
            calculate_contradiction_confidence(
                contradiction_results
            )
        )

        print(
            f"Comparable pairs: "
            f"{len(contradiction_results)}"
        )

        print(
            f"New contradiction rows stored: "
            f"{len(contradiction_rows)}"
        )

        print(
            f"Contradiction confidence: "
            f"{contradiction_confidence}/10"
        )

        # ====================================================
        # STEP 9: OVERALL CONFIDENCE
        # ====================================================

        print()
        print("=" * 70)
        report("confidence", 95, "Calculating the final trust score")
        print("STEP 9: CALCULATING OVERALL CONFIDENCE")
        print("=" * 70)

        evidence_strength_average = (
            sum(all_evidence_strength_scores)
            / len(all_evidence_strength_scores)
            if all_evidence_strength_scores
            else 0
        )

        verification_average = (
            sum(all_verification_scores)
            / len(all_verification_scores)
            if all_verification_scores
            else 0
        )

        skeptic_average = (
            sum(all_skeptic_scores)
            / len(all_skeptic_scores)
            if all_skeptic_scores
            else 0
        )

        confidence_result = calculate_confidence(

            evidence_strength=round(
                evidence_strength_average,
                2
            ),

            verification_score=round(
                verification_average,
                2
            ),

            contradiction_score=(
                contradiction_confidence
            ),

            skeptic_score=round(
                skeptic_average,
                2
            ),

            corroborated=is_corroborated(
                contradiction_results
            ),
        )

        print(
            f"Evidence Strength : "
            f"{confidence_result.breakdown['Evidence Strength']}/10"
        )

        print(
            f"Verification     : "
            f"{confidence_result.breakdown['Verification']}/10"
        )

        print(
            f"Contradiction    : "
            f"{confidence_result.breakdown['Contradiction']}/10"
        )

        print(
            f"Skeptic          : "
            f"{confidence_result.breakdown['Skeptic']}/10"
        )

        print()
        print(
            f"OVERALL CONFIDENCE: "
            f"{confidence_result.overall_score}/10"
        )

        print(
            f"CONFIDENCE LEVEL: "
            f"{confidence_result.confidence_level}"
        )

        # ====================================================
        # STEP 10: FINAL SUMMARY
        # ====================================================

        final_result = {
            "status": "success",

            "query": query,

            "papers_retrieved": len(papers),

            "papers": papers,

            "claims_extracted": len(all_claim_results),

            "query_models": query_models,

            "claims_skipped_other_models": skipped_other_models,

            "skipped_claims": skipped_claims[:30],

            "claims": all_claim_results,

            "contradictions": contradiction_results,

            "confidence": {
                "overall_score":
                    confidence_result.overall_score,

                "confidence_level":
                    confidence_result.confidence_level,

                "breakdown":
                    confidence_result.breakdown,

                "corroborated":
                    confidence_result.corroborated,

                "single_source_cap":
                    confidence_result.capped,

                "uncapped_score":
                    confidence_result.uncapped_score,
            },
        }

        print()
        print("=" * 70)
        print("PIPELINE COMPLETED")
        print(f"[timing] TOTAL pipeline runtime: {time.perf_counter() - pipeline_start:.2f}s")
        print("=" * 70)

        return final_result

    except Exception:

        session.rollback()

        raise

    finally:

        session.close()


# ============================================================
# FOLLOW-UP: LOOK FOR A SECOND SOURCE
# ============================================================
# When the first pass finds the result in only one paper, the agents act on
# that: the retrieval agent is sent back with a query aimed at papers that
# report the same model as a baseline, and the whole team re-checks the
# result with the extra papers. Extraction answers are cached by prompt
# fingerprint, so papers already read are not sent to Gemini again.

FOLLOWUP_MAX_RESULTS = 8


def build_followup_queries(query: str) -> list:
    """Queries aimed at papers that use the asked model as a baseline."""
    models = extract_query_models(query)
    from unified_retriever import UnifiedPaperRetriever
    benchmarks = list(
        UnifiedPaperRetriever._find_query_benchmark_targets(query)
    )
    if not models or not benchmarks:
        return []
    model, benchmark = models[0], benchmarks[0]
    return [
        f"{benchmark} accuracy of {model} compared with other models as a baseline",
    ]


def needs_second_source(result: dict) -> bool:
    confidence = (result or {}).get("confidence") or {}
    return bool(
        (result or {}).get("claims")
        and not confidence.get("corroborated", True)
    )


def run_pipeline_with_followup(
    query: str,
    max_results: int = 8,
    progress_callback=None,
):
    """Run the pipeline; if no second paper confirms the result, search again."""

    def scaled(low, high, prefix="", fixed_stage=None):
        def callback(stage, percent, message):
            if progress_callback is None:
                return
            progress_callback(
                fixed_stage or stage,
                low + int((high - low) * percent / 100),
                prefix + message,
            )
        return callback

    first = run_pipeline(
        query=query,
        max_results=max_results,
        progress_callback=scaled(0, 80),
    )

    followup = {
        "attempted": False,
        "query": None,
        "papers_added": 0,
        "corroborated": not needs_second_source(first),
    }
    first["followup"] = followup

    if not needs_second_source(first):
        return first

    queries = build_followup_queries(query)
    if not queries:
        return first

    followup["attempted"] = True
    followup["query"] = queries[0]
    if progress_callback is not None:
        # Shown on the "Compare Papers" step: this is the comparison
        # agent asking retrieval for more papers.
        progress_callback(
            "contradictions", 82,
            "Only one paper reports this result: looking for a second source",
        )

    known_ids = {str(paper.get("id")) for paper in first.get("papers", [])}
    try:
        extra = [
            paper
            for paper in get_papers_from_retrieval(
                queries[0], max_results=FOLLOWUP_MAX_RESULTS
            )
            if str(paper.get("id")) not in known_ids
        ]
    except Exception as error:
        print(f"[warn] follow-up search failed: {error}")
        extra = []

    print(f"[follow-up] {len(extra)} new papers from: {queries[0]!r}")
    if not extra:
        return first

    second = run_pipeline(
        query=query,
        max_results=max_results,
        progress_callback=scaled(
            82, 100, "Second-source check: ", fixed_stage="contradictions"
        ),
        papers_override=list(first.get("papers", [])) + extra,
        keep_query_filter=True,
    )

    # Keep the better-supported answer; never lose claims found the first time.
    if len(second.get("claims", [])) < len(first.get("claims", [])):
        followup["papers_added"] = len(extra)
        return first

    followup["papers_added"] = len(extra)
    followup["corroborated"] = not needs_second_source(second)
    second["followup"] = followup
    return second


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    # Run only the deterministic contradiction regression test with:
    #     python test_pipeline.py --regression
    #
    # Run only the deterministic evidence verification regression test with:
    #     python test_pipeline.py --evidence-regression
    #
    # Run the normal live integration pipeline with:
    #     python test_pipeline.py
    if "--regression" in sys.argv:
        run_contradiction_regression_test()
        raise SystemExit(0)

    if "--evidence-regression" in sys.argv:
        run_evidence_verification_regression_test()
        raise SystemExit(0)

    result = run_pipeline(max_results=15)

    print()
    print("=" * 70)
    print("FINAL RESULT")
    print("=" * 70)

    print(
        f"Query: "
        f"{result['query']}"
    )

    print(
        f"Papers: "
        f"{result['papers_retrieved']}"
    )

    print(
        f"Claims: "
        f"{result['claims_extracted']}"
    )

    print(
        f"Contradiction pairs: "
        f"{len(result['contradictions'])}"
    )

    print(
        f"Overall confidence: "
        f"{result['confidence']['overall_score']}/10"
    )

    print(
        f"Confidence level: "
        f"{result['confidence']['confidence_level']}"
    )