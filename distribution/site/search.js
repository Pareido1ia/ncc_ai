const clauseId = String.raw`(?:\d+(?:\.\d+)+[a-z]?|[a-z]+\d+[a-z]+\d+[a-z]?)`;
const clauseReference = String.raw`(?:(act|nsw|nt|qld|sa|tas|vic|wa)\s+)?(${clauseId})`;
const clauseQuery = new RegExp(String.raw`\b(?:clause\s+)?${clauseReference}(?:\s*\([^()]+\))*\b`, "i");
const clauseHeading = new RegExp(String.raw`^${clauseReference}(?=\s|$)`, "i");

export function prepareSearch(query) {
  const text = query.trim().toLowerCase();
  const match = text.match(clauseQuery);
  const clause = match ? { jurisdiction: match[1], id: match[2] } : null;
  // Keep topic words for relevance scoring, while allowing exact clause
  // headings within a longer query to receive the same priority as bare IDs.
  const keywordText = text;
  const terms = [...new Set(keywordText.match(/[\p{L}\p{N}_]+/gu) ?? [])];
  return { clause, terms, text: keywordText };
}

export function clauseRank(heading, clause) {
  if (!clause) return 0;
  const match = heading.toLowerCase().match(clauseHeading);
  if (!match || match[2] !== clause.id) return 0;
  const jurisdiction = match[1];
  if (jurisdiction === clause.jurisdiction) return 2;
  return clause.jurisdiction && jurisdiction ? 0 : 1;
}

function scoreRecord(record, terms, query) {
  const heading = record.heading.toLowerCase();
  const haystack = `${heading}\n${record.file}\n${record.text}`.toLowerCase();
  let score = heading.includes(query) ? 16 : 0;
  for (const term of terms) {
    const headingHits = heading.split(term).length - 1;
    const allHits = haystack.split(term).length - 1;
    score += headingHits * 8 + Math.min(allHits, 12);
  }
  return score;
}

export function rankBrowserResults(records, { clause, terms, text }, limit = 30) {
  if (!terms.length) return [];
  return records.map((record) => ({
    record,
    exact: clauseRank(record.heading, clause),
    score: scoreRecord(record, terms, text),
  }))
    .filter(({ exact, score }) => exact || score)
    .sort((a, b) => b.exact - a.exact || b.score - a.score)
    .slice(0, limit);
}
