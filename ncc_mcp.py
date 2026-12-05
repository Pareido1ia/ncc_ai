#!/usr/bin/env python3
"""Read-only MCP tools for searching the NCC Markdown conversion."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent
MARKDOWN = ROOT / "markdown"
CONTENT_VERSION = json.loads(
    (ROOT / "distribution" / "content-version.json").read_text(encoding="utf-8")
)
SOURCE_VERSIONS = CONTENT_VERSION["source_package_versions"]
CLAUSE_ID = r"(?:\d+(?:\.\d+)+[a-z]?|[a-z]+\d+[a-z]+\d+[a-z]?)"
CLAUSE_REFERENCE = rf"(?:(act|nsw|nt|qld|sa|tas|vic|wa)\s+)?({CLAUSE_ID})"
CLAUSE_QUERY = re.compile(rf"(?:clause\s+)?{CLAUSE_REFERENCE}(?:\s*\([^()]+\))*\.?")
CLAUSE_HEADING = re.compile(rf"{CLAUSE_REFERENCE}(?=\s|$)")
VOLUME_NAMES = {
    "ncc-2025-abcb-housing-provisions": "NCC 2025 ABCB Housing Provisions",
    "ncc-2025-livable-housing-design": "NCC 2025 Livable Housing Design",
    "ncc-2025-volume-one": "NCC 2025 Volume One",
    "ncc-2025-volume-two": "NCC 2025 Volume Two",
    "ncc-2025-volume-three": "NCC 2025 Volume Three",
}
mcp = FastMCP("NCC AI", instructions=(
    "Search and read the NCC 2025 Markdown conversion. Cite volume and exact "
    "clause, subclause, table or figure. Check Glossary definitions, state and "
    "territory variations, and cross-references. This conversion can have gaps; "
    "direct users to verify consequential answers against https://ncc.abcb.gov.au/. "
    f"Content basis: {CONTENT_VERSION['edition']}, {CONTENT_VERSION['source']}. "
    "Use list_ncc_volumes to check the source version for each volume."
))


def _parts() -> list[Path]:
    return sorted(MARKDOWN.glob("*/parts/*.md"))


def _split_file(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    volume_id = path.relative_to(MARKDOWN).parts[0]
    volume = VOLUME_NAMES.get(volume_id, volume_id)
    section = path.stem
    section_line = 1
    body: list[str] = []
    records: list[dict[str, str]] = []

    def save() -> None:
        content = "\n".join(body).strip()
        if content:
            records.append({
                "volume": volume,
                "path": path.relative_to(MARKDOWN).as_posix(),
                "heading": section,
                "line": str(section_line),
                "text": content,
            })

    for number, line in enumerate(lines, start=1):
        if line.startswith("#"):
            save()
            section = line.lstrip("# ").strip() or path.stem
            section_line = number
            body = [line]
        else:
            body.append(line)
    save()
    return records


def _corpus() -> list[dict[str, str]]:
    # The Markdown text is small enough to keep in memory; cache it for the
    # lifetime of the service process instead of rescanning files per query.
    if not hasattr(_corpus, "records"):
        _corpus.records = [record for path in _parts() for record in _split_file(path)]  # type: ignore[attr-defined]
    return _corpus.records  # type: ignore[attr-defined]


def _tokens(value: str) -> list[str]:
    return re.findall(r"[\w]+", value.casefold(), flags=re.UNICODE)


def _clause_rank(heading: str, query: re.Match[str] | None) -> int:
    if query is None:
        return 0
    match = CLAUSE_HEADING.match(heading)
    if match is None or match[2] != query[2]:
        return 0
    if match[1] == query[1]:
        return 2
    return 0 if match[1] and query[1] else 1


@mcp.tool()
def list_ncc_volumes() -> str:
    """List available volumes and the source version for each."""
    volumes = "\n".join(f"{volume}: {name} (source {SOURCE_VERSIONS[volume]})" for volume, name in VOLUME_NAMES.items())
    basis = f"Content basis: {CONTENT_VERSION['edition']}, {CONTENT_VERSION['source']}"
    return f"{basis}\n\n{volumes}"


@mcp.tool()
def search_ncc(query: str, volume: str = "", max_results: int = 8) -> str:
    """Search by topic, phrase, clause number, table, or figure.

    `volume` is optional; use a volume id such as `ncc-2025-volume-one` to
    narrow the search. Returns ranked text passages with source paths.
    """
    query_text = query.casefold().strip()
    clause = CLAUSE_QUERY.fullmatch(query_text)
    keyword_query = clause[2] if clause else query_text
    terms = list(dict.fromkeys(_tokens(keyword_query)))
    if not terms:
        return "Enter a topic, phrase, or clause number to search."
    max_results = max(1, min(int(max_results), 15))
    normalized_volume = volume.strip().casefold()
    hits: list[tuple[int, int, dict[str, str]]] = []
    for record in _corpus():
        if normalized_volume and normalized_volume not in record["path"].casefold() and normalized_volume not in record["volume"].casefold():
            continue
        heading = record["heading"].casefold()
        haystack = f"{heading}\n{record['path']}\n{record['text']}".casefold()
        exact = _clause_rank(heading, clause)
        score = 20 if keyword_query in heading else 0
        for term in terms:
            score += min(10, heading.count(term)) * 8
            score += min(12, haystack.count(term))
        if exact or score:
            hits.append((exact, score, record))
    hits.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if not hits:
        return "No matches found. Try a shorter phrase, clause number, or volume id."
    output = []
    for _, score, record in hits[:max_results]:
        excerpt = re.sub(r"\s+", " ", record["text"]).strip()
        if len(excerpt) > 2200:
            excerpt = excerpt[:2200].rsplit(" ", 1)[0] + " … [passage shortened]"
        output.append(
            f"[{record['volume']} — {record['heading']}]\n"
            f"Source: markdown/{record['path']}#L{record['line']} (rank {score})\n{excerpt}"
        )
    return "\n\n---\n\n".join(output)


@mcp.tool()
def read_ncc_file(path: str, max_characters: int = 18000) -> str:
    """Read a Markdown file from `markdown/` by its relative path.

    Example: `ncc-2025-volume-one/parts/007-Part-A1-Interpreting-the-NCC.md`.
    Use search_ncc first to find the source path. Output is capped to keep
    tool results manageable.
    """
    relative = Path(path.replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".md":
        return "Invalid path. Supply a relative Markdown path within the NCC volume folders."
    target = (MARKDOWN / relative).resolve()
    if not target.is_relative_to(MARKDOWN.resolve()) or not target.is_file():
        return "File not found in the Markdown source folders."
    text = target.read_text(encoding="utf-8-sig")
    limit = max(1000, min(int(max_characters), 30000))
    if len(text) > limit:
        text = text[:limit] + "\n\n[File output shortened. Consult the full source file for remaining content.]"
    return f"Source: markdown/{relative.as_posix()}\n\n{text}"


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
    )
