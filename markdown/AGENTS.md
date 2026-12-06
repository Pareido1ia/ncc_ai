# Reading these NCC files (instructions for AI agents)

This folder holds the Australian National Construction Code (NCC) converted from
the ABCB's XML downloads to Markdown by `ncc_to_md.py`. It is a conversion, not
the authoritative text: for anything that matters, cite the clause number so a
person can check it against the published NCC at ncc.abcb.gov.au.

## Volumes in this folder

- `ncc-2025-abcb-housing-provisions/` — ABCB Housing Provisions contents
- `ncc-2025-livable-housing-design/` — Livable Housing Design contents
- `ncc-2025-volume-one/` — NCC 2025 Volume One - Building Code of Australia Class 2 to 9 buildings contents
- `ncc-2025-volume-three/` — NCC 2025 Volume Three - Plumbing Code of Australia contents
- `ncc-2025-volume-two/` — NCC 2025 Volume Two - Building Code of Australia Class 1 and 10 buildings contents

Clause numbers are only unique within a volume (C2D4 is a fire-resistance clause
in Volume One and a drainage clause in Volume Three), so always say which volume
a clause comes from. Volume Two frequently defers to the ABCB Housing Provisions
for its detailed requirements; follow that reference into the other folder.

## How to find things

1. Open the volume's `index.md`. It lists every Part, Specification and
   front-matter page with a link to its file in `parts/`.
2. Read the whole part file. Files are numbered in document order and each is a
   self-contained Part with its clauses, tables, figures and state variations.
3. To locate a known clause, search `parts/` for its number (e.g. `D4D6` or
   `10.4.1`); it appears as a heading. Cross-references in the text are plain
   clause numbers, so the same search follows them.
4. The volume is split into Part-sized files. Read the relevant files in
   `parts/` rather than trying to load an entire volume at once.

## Conventions in the text

- **Defined terms are in italics** (*required*, *fire wall*). They have a
  specific legal meaning. Look them up in that volume's Glossary file or
  Schedule 1 before relying on the everyday meaning: the Glossary part file. Abbreviations
  and Symbols have their own files beside it.
- **Clause structure** is written literally: `**(1)**` is a subclause, then list
  items `(a)`, `(i)`, `(A)`. Quote these labels when citing, e.g. D4D6(1)(a)(ii).
- **State and territory variations** appear in quote blocks headed like
  `NSW variation — replaces subclause (1)`. Text outside those blocks is the
  national text. A variation applies only in the named state or territory, where
  it overrides the national text. Clauses, Parts, tables and definitions headed
  with a state prefix (`NSW D3D32`, `WA Part H9`) exist only in that state. If
  the question does not say where the building is, ask, or give the national
  answer and list the variations that would change it.
- **Applicability** must be determined from the provision's text, Applications,
  Limitations, exemptions and cross-references. Raw XML `building` and `climate`
  attributes are kept separately in each volume's `source-metadata.json` for
  provenance. Their inclusion/exclusion semantics are unverified; do not use
  them as applicability statements or rely on such labels in older conversions.
- **XML variation position** preserves the XML's start/middle/end insertion
  grouping for state subclause variations.
- **Other quote blocks** are labelled Explanatory Information, Notes,
  Applications, Limitations or Exemptions. Explanatory Information is guidance
  and is not mandatory; the others qualify the clause they follow.
- `*[Previously 2019: D3.5]*` under a clause heading is its number in an earlier
  edition.
- **Tables:** merged cells are repeated into every cell they covered, and
  multi-row headers are joined with " — ". Table Notes follow the table.
- **Equations** are LaTeX-style text between `$` signs.
- **Figures** are SVG files in `images/`, linked with their caption. Dimensions
  shown only in a figure are not in the text; open the SVG if they matter.
- `*[Conversion note: ...]*` marks content that was missing from the source
  download. Do not guess what it said; say it is missing and refer the reader to
  the published NCC. Each volume's `conversion-warnings.txt` lists these gaps.

## Not included

Other non-prose XML metadata may not be represented unless stated above.
