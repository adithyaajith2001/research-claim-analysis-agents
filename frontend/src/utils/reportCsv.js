// CSV export of a report: one file with the claims, then the cross-paper
// comparisons. Opens in Excel (UTF-8 with BOM).
import { claimVerdict, claimSourceText } from "./reportHelpers";

function cell(value) {
  if (value === null || value === undefined) return "";
  const text = String(value).replace(/\r?\n/g, " ").trim();
  return /[",]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function row(values) {
  return values.map(cell).join(",");
}

export function buildReportCsv(data) {
  const claims = Array.isArray(data?.extractedClaims) ? data.extractedClaims : [];
  const comparisons = Array.isArray(data?.contradictions) ? data.contradictions : [];
  const lines = [];

  lines.push(row(["Question", data?.topic || ""]));
  lines.push(row(["Overall confidence", data?.confidence ?? "", data?.confidenceLevel || ""]));
  lines.push("");

  lines.push(row([
    "Paper", "Model", "Benchmark", "Setting", "Value", "Verdict",
    "Verification", "Evidence strength", "Skeptic", "Skeptic concerns",
    "Source text", "Claim",
  ]));
  for (const claim of claims) {
    lines.push(row([
      claim.paper_title,
      claim.model_name,
      claim.benchmark,
      claim.evaluation_setting,
      claim.reported_value,
      claimVerdict(claim).label,
      claim.verification_score,
      claim.evidence_strength_score,
      claim.skeptic_score,
      (claim.skeptic?.concerns || []).join("; "),
      claimSourceText(claim),
      claim.claim,
    ]));
  }

  if (comparisons.length > 0) {
    lines.push("");
    lines.push(row([
      "Comparison", "Model", "Benchmark", "Value A", "Value B", "Gap",
      "Severity", "Evidence-weighted severity", "Claim A", "Claim B",
    ]));
    for (const pair of comparisons) {
      lines.push(row([
        pair.relation_type,
        pair.model_label || pair.model_name,
        pair.benchmark_name,
        pair.reported_value_a,
        pair.reported_value_b,
        pair.value_diff,
        pair.relation_type === "Agrees" ? "" : pair.severity,
        pair.relation_type === "Agrees" ? "" : pair.evidence_weighted_severity,
        pair.claim_a_text,
        pair.claim_b_text,
      ]));
    }
  }

  return lines.join("\r\n");
}

export function downloadReportCsv(data) {
  const csv = "﻿" + buildReportCsv(data);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const name = String(data?.topic || "report")
    .replace(/[^a-z0-9]+/gi, "-")
    .replace(/^-|-$/g, "")
    .toLowerCase();
  link.href = url;
  link.download = `${name || "report"}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
