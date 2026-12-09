// Paper network: the papers this report used, and how their results relate.
//
// Each circle is a paper that reported a matching result (bigger = more
// results). A line joins two papers whose results were compared: green when
// they agree, red when they contradict. Drawn with plain SVG, no library.
import { useMemo, useState } from "react";

const WIDTH = 640;
const HEIGHT = 380;
const CENTER = { x: WIDTH / 2, y: HEIGHT / 2 };

function shortTitle(title, max = 34) {
  // Kept short so labels of neighbouring papers do not overlap.
  const text = String(title || "Untitled paper");
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

export function buildNetwork(claims, comparisons) {
  const papers = new Map();
  const claimPaper = new Map();

  for (const claim of claims || []) {
    const id = String(claim.paper_id ?? claim.paper_title ?? "");
    if (!id) continue;
    if (!papers.has(id)) {
      papers.set(id, { id, title: claim.paper_title, results: 0, verification: [] });
    }
    const paper = papers.get(id);
    paper.results += 1;
    const score = Number(claim.verification_score);
    if (Number.isFinite(score)) paper.verification.push(score);
    if (claim.claim_id !== undefined) claimPaper.set(claim.claim_id, id);
  }

  const links = new Map();
  for (const pair of comparisons || []) {
    const a = claimPaper.get(pair.claim_a_id);
    const b = claimPaper.get(pair.claim_b_id);
    if (!a || !b || a === b) continue;
    const key = [a, b].sort().join("|");
    if (!links.has(key)) links.set(key, { a, b, agree: 0, contradict: 0, gaps: [] });
    const link = links.get(key);
    if (pair.relation_type === "Agrees") link.agree += 1;
    else link.contradict += 1;
    const gap = Number(pair.value_diff);
    if (Number.isFinite(gap)) link.gaps.push(gap);
  }

  return { papers: [...papers.values()], links: [...links.values()] };
}

export default function PaperNetwork({ claims, comparisons }) {
  const [hover, setHover] = useState(null);
  const { papers, links } = useMemo(
    () => buildNetwork(claims, comparisons),
    [claims, comparisons]
  );

  if (papers.length === 0) return null;

  // Papers on a circle; a single paper sits in the middle.
  const radius = papers.length === 1 ? 0 : Math.min(140, 60 + papers.length * 14);
  const position = new Map(
    papers.map((paper, index) => {
      const angle = (2 * Math.PI * index) / papers.length - Math.PI / 2;
      return [
        paper.id,
        {
          x: CENTER.x + radius * 1.6 * Math.cos(angle),
          y: CENTER.y + radius * Math.sin(angle)
        }
      ];
    })
  );
  const maxResults = Math.max(...papers.map((p) => p.results));
  const nodeRadius = (paper) => 10 + 12 * (paper.results / maxResults);
  const hovered = papers.find((p) => p.id === hover);

  return (
    <figure className="rc-card" style={{ margin: "0 0 1.25rem", padding: "1rem" }}>
      <figcaption style={{ marginBottom: "0.5rem" }}>
        <strong>Paper network</strong>
        <span style={{ color: "var(--muted)", marginLeft: "0.5rem", fontSize: "0.9em" }}>
          {papers.length} paper{papers.length === 1 ? "" : "s"} with matching results,{" "}
          {links.length} compared pair{links.length === 1 ? "" : "s"}
        </span>
      </figcaption>

      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        width="100%"
        role="img"
        aria-label={`Network of ${papers.length} papers and ${links.length} comparisons`}
        style={{ maxHeight: 380, display: "block" }}
      >
        {/* paper to paper comparisons */}
        {links.map((link) => {
          const a = position.get(link.a);
          const b = position.get(link.b);
          const color = link.contradict > 0 ? "var(--low)" : "var(--high)";
          const gap = link.gaps.length ? Math.max(...link.gaps) : null;
          return (
            <g key={`${link.a}|${link.b}`}>
              <line
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                stroke={color}
                strokeWidth={2 + Math.min(4, link.agree + link.contradict)}
                strokeOpacity="0.85"
              >
                <title>
                  {`${link.agree} agree, ${link.contradict} contradict` +
                    (gap !== null ? `; largest gap ${gap.toFixed(1)}` : "")}
                </title>
              </line>
              {gap !== null && (
                <text
                  x={(a.x + b.x) / 2}
                  y={(a.y + b.y) / 2 - 6}
                  textAnchor="middle"
                  fontSize="11"
                  fill={color}
                  stroke="var(--card, #fff)"
                  strokeWidth="4"
                  paintOrder="stroke"
                >
                  gap {gap.toFixed(1)}
                </text>
              )}
            </g>
          );
        })}

        {/* papers */}
        {papers.map((paper) => {
          const p = position.get(paper.id);
          const r = nodeRadius(paper);
          const below = p.y >= CENTER.y;
          return (
            <g
              key={paper.id}
              onMouseEnter={() => setHover(paper.id)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(paper.id)}
              onBlur={() => setHover(null)}
              tabIndex={0}
              style={{ cursor: "default", outline: "none" }}
            >
              <circle
                cx={p.x}
                cy={p.y}
                r={r}
                fill="var(--card-2)"
                stroke={hover === paper.id ? "var(--accent)" : "var(--accent-2)"}
                strokeWidth={hover === paper.id ? 3 : 2}
              />
              <text x={p.x} y={p.y + 4} textAnchor="middle" fontSize="11" fill="var(--text)">
                {paper.results}
              </text>
              <text
                x={p.x}
                y={below ? p.y + r + 14 : p.y - r - 6}
                textAnchor="middle"
                fontSize="11"
                fill="var(--text)"
              >
                {shortTitle(paper.title)}
              </text>
            </g>
          );
        })}
      </svg>

      <p style={{ color: "var(--muted)", fontSize: "0.85em", margin: "0.5rem 0 0" }}>
        {hovered
          ? `${hovered.title}: ${hovered.results} matching result${hovered.results === 1 ? "" : "s"}` +
            (hovered.verification.length
              ? `, average verification ${(
                  hovered.verification.reduce((s, v) => s + v, 0) / hovered.verification.length
                ).toFixed(1)}/10`
              : "")
          : "Number in a circle = matching results from that paper. Green line = results agree, red = they contradict. Hover a paper for details."}
      </p>
    </figure>
  );
}
