// Claim checking: the user can type a claim instead of a question,
// e.g. "Mistral 7B scores 64% on MMLU". The report then gives a verdict on
// that exact number against the values the papers report.

// A number counts as the claimed value only after a reporting word, so model
// names ("Llama 2 13B", "GPT-4") are never read as the value.
const CLAIM_PATTERN =
  /\b(?:scores?|scored|achieves?|achieved|gets?|got|reaches|reached|reports?|reported|hits?|has|had|is|was|of|at|=|:)\s*(?:an?\s+)?(?:accuracy\s+of\s+|score\s+of\s+)?(-?\d+(?:\.\d+)?)\s*(%?)(?![\w.])/i;

// Within this many points of a paper's value the claim "matches".
export const MATCH_TOLERANCE = 0.5;
// Within this many points it is "close" (rounding, a different run, a re-evaluation).
export const CLOSE_TOLERANCE = 3.0;

export function claimedValue(topic) {
  const match = String(topic || "").match(CLAIM_PATTERN);
  if (!match) return null;
  const value = Number(match[1]);
  if (!Number.isFinite(value) || value < 0 || value > 100) return null;
  return value;
}

export function isClaimCheck(topic) {
  return claimedValue(topic) !== null;
}

function paperValues(claims) {
  return (claims || [])
    .map((claim) => ({
      value: Number(String(claim.reported_value ?? "").replace(/[^0-9.-]/g, "")),
      paper: claim.paper_title || "a paper"
    }))
    .filter((item) => Number.isFinite(item.value));
}

const fmt = (value) => Number(value).toFixed(1);

/**
 * Verdict for a claim-style topic, or null when the topic is a question.
 * { tone: "high" | "medium" | "low" | "none", label, text, claimed, closest }
 */
export function topicClaimVerdict(topic, claims) {
  const claimed = claimedValue(topic);
  if (claimed === null) return null;

  const values = paperValues(claims);
  if (values.length === 0) {
    return {
      tone: "none",
      label: "Could not check",
      claimed,
      closest: null,
      text: `No paper result for this model and benchmark was found, so the claimed ${fmt(claimed)} could not be checked either way.`
    };
  }

  const closest = values.reduce((best, item) =>
    Math.abs(item.value - claimed) < Math.abs(best.value - claimed) ? item : best
  );
  const gap = Math.abs(closest.value - claimed);
  const others = values.length > 1 ? ` (${values.length} reported values in total)` : "";

  if (gap <= MATCH_TOLERANCE) {
    return {
      tone: "high",
      label: "Claim matches the papers",
      claimed,
      closest,
      text:
        gap < 0.05
          ? `${closest.paper} reports ${fmt(closest.value)}, the same as the claimed ${fmt(claimed)}${others}.`
          : `${closest.paper} reports ${fmt(closest.value)}, within rounding of the claimed ${fmt(claimed)}${others}.`
    };
  }
  if (gap <= CLOSE_TOLERANCE) {
    return {
      tone: "medium",
      label: "Close, but not exact",
      claimed,
      closest,
      text: `The closest reported value is ${fmt(closest.value)} (${closest.paper}), ${fmt(gap)} points from the claimed ${fmt(claimed)}${others}. Check the setting (for example 5-shot vs 0-shot) before quoting it.`
    };
  }
  return {
    tone: "low",
    label: "Claim not supported",
    claimed,
    closest,
    text: `No paper reports a value near ${fmt(claimed)}. The closest is ${fmt(closest.value)} (${closest.paper}), ${fmt(gap)} points away${others}.`
  };
}
