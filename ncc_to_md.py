#!/usr/bin/env python3
"""Convert NCC (National Construction Code) XML zip downloads to Markdown.

Usage:
    python3 ncc_to_md.py                  # every *.zip beside this script -> ./markdown/
    python3 ncc_to_md.py a.zip b.zip      # specific zips
    python3 ncc_to_md.py -o out_dir       # choose the output folder

Each zip is one volume. For every volume the script writes:

    <out>/<volume>/index.md         table of contents linking to document files
    <out>/<volume>/parts/NNN-*.md   one file per Part / Specification / Schedule / page
    <out>/<volume>/images/*.svg     figures referenced from the markdown
    <out>/<volume>/source-metadata.json  uninterpreted XML attributes for provenance
    <out>/AGENTS.md                 how an AI agent should read the output

To regenerate the Markdown, place one or more ABCB source ZIP files beside this
script or pass their paths on the command line. Both the legacy XMLs/
FlattenedFile.xml format and the current contents.xml format are supported.

The zips are read in place (nothing is extracted except the SVG figures), and a
volume's output folder is rebuilt from scratch on every run. Standard library
only; needs Python 3.8+.

Current source ZIPs contain a self-contained contents.xml, schema files and
images. Legacy ZIPs contain XMLs/FlattenedFile.xml plus referenced XML files.
The separate schema-only ZIP is not a volume and is ignored during discovery.
"""
import argparse
import difflib
import json
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

TC = "{urn:xpressauthor:trackchanges}"
MARKER = ".generated-by-ncc_to_md"
MISSING = ("*[Conversion note: the {} content is missing from the source download, "
           "so it could not be included here. Refer to the published NCC.]*")
IMG = "\x00IMG\x00"  # placeholder for the relative path to the images folder

SUBTOPIC = {
    "objective": "Objectives",
    "functional": "Functional Statements",
    "performance": "Performance Requirements",
    "verification": "Verification Methods",
    "provision": "Deemed-to-Satisfy Provisions",
    "governance": "Governing Requirements",
}
CALLOUT = {
    "info": "Explanatory Information",
    "notes": "Notes",
    "application": "Applications",
    "exemption": "Exemptions",
    "limitation": "Limitations",
}
BLOCK_TAGS = {
    "ol", "ul", "table-reference", "image-reference", "equation-block",
    "signage", "callout", "p", "subclause", "section", "desc-note",
    "content", "h2", "h3", "subclause-variation",
}
SUP = str.maketrans("0123456789+-−()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁽⁾ⁿ")
SUB = str.maketrans("0123456789+-−()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₍₎")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def squash(s):
    return re.sub(r"\s+", " ", s or "")


def esc(s):
    """Normalise whitespace and escape the characters Markdown would eat."""
    return squash(s).replace("\\", "\\\\").replace("*", "\\*").replace("|", "\\|")


def wrap(mark, s):
    """Wrap s in emphasis marks, keeping surrounding spaces outside them."""
    core = s.strip()
    if not core:
        return s
    lead = s[: len(s) - len(s.lstrip())]
    trail = s[len(s.rstrip()):]
    return f"{lead}{mark}{core}{mark}{trail}"


def slugify(s, limit=70):
    s = re.sub(r"[^A-Za-z0-9.]+", "-", s).strip("-.")
    return s[:limit].rstrip("-.") or "untitled"


def roman(n):
    out = ""
    for v, r in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                 (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out += r
            n -= v
    return out


def alpha(n):
    """1 -> a, 26 -> z, 27 -> aa, 28 -> bb (the NCC convention)."""
    return chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1)


def list_label(style, n):
    if style == "alpha":
        return f"({alpha(n)})"
    if style == "roman":
        return f"({roman(n)})"
    if style == "ALPHA":
        return f"({alpha(n).upper()})"
    if style == "numbered":
        return f"{n}."
    return ""


NEXT_STYLE = {"alpha": "roman", "roman": "ALPHA", "ALPHA": "alpha", "numbered": "alpha"}


def img_key(stem):
    """Image files and the XML that points at them differ in punctuation (9.6.1a vs 9-6-1a)."""
    return re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")


def is_deleted(e):
    return e.get(TC + "type") == "delete"


# --------------------------------------------------------------------------
# MathML -> LaTeX-ish text
# --------------------------------------------------------------------------

def mathml(e):
    tag = e.tag
    kids = [k for k in e if k.tag != "annotation"]
    if tag in ("mi", "mn", "mo", "mtext"):
        t = (e.text or "").replace("​", "")
        t = squash(t).strip()
        if tag == "mo" and t and t not in "()[]{}|,.":
            return f" {t} " if len(t) == 1 and not t.isalnum() and t not in "∑∏∫√" else t
        return t
    parts = [mathml(k) for k in kids]
    g = lambda i: "{" + (parts[i].strip() if i < len(parts) else "") + "}"
    if tag == "msub":
        return f"{parts[0].strip()}_{g(1)}" if parts else ""
    if tag == "msup":
        return f"{parts[0].strip()}^{g(1)}" if parts else ""
    if tag in ("msubsup", "munderover"):
        return f"{parts[0].strip()}_{g(1)}^{g(2)}" if parts else ""
    if tag == "mfrac":
        return f"\\frac{g(0)}{g(1)}"
    if tag == "msqrt":
        return "\\sqrt{" + "".join(parts).strip() + "}"
    if tag == "mover":
        over = parts[1].strip() if len(parts) > 1 else ""
        base = parts[0].strip() if parts else ""
        if over in ("¯", "‾", "_", "̅"):
            return f"\\bar{{{base}}}"
        if over in ("˙", "."):
            return f"\\dot{{{base}}}"
        return f"\\overset{{{over}}}{{{base}}}"
    if tag == "mfenced":
        return e.get("open", "(") + ", ".join(p.strip() for p in parts) + e.get("close", ")")
    return "".join(parts)  # math, semantics, mrow, mstyle, mathML, ...


def equation(e):
    m = e.find("mathML")
    return re.sub(r" {2,}", " ", mathml(m)).strip() if m is not None else ""


# --------------------------------------------------------------------------
# one volume
# --------------------------------------------------------------------------

class Volume:
    def __init__(self, zip_path):
        self.zip_path = Path(zip_path)
        self.name = self._default_name(self.zip_path.stem)
        self.warnings = []
        self.by_id = {}        # root element id -> (file stem, root element)
        self.by_file = {}      # file name -> (file stem, root element)
        self.by_num = {}       # (kind, number) -> [(file stem, root element), ...]
        self.images = {}       # normalised stem -> zip member name
        self.used_images = {}  # output file name -> zip member name
        self.flat = None
        self._load()
        self.in_map = {e.get("id") for e in self.flat.iter() if e.get("id")}

    def warn(self, msg):
        self.warnings.append(msg)

    def _load(self):
        with zipfile.ZipFile(self.zip_path) as z:
            names = z.namelist()
            contents_name = next((name for name in names if PurePosixPath(name).name.lower() == "contents.xml"), None)
            if contents_name:
                self._load_contents_xml(z, contents_name, names)
                return

            # Legacy ABCB downloads store a flattened document map and its
            # referenced XML fragments under XMLs/.
            xml_map = next((name for name in names
                           if name.lower().endswith("/xmls/flattenedfile.xml") or
                           name.lower() == "xmls/flattenedfile.xml"), None)
            if not xml_map:
                raise SystemExit(f"{self.zip_path}: no contents.xml or XMLs/FlattenedFile.xml found; "
                                 "this is not a supported NCC source ZIP")
            self.source_xml = xml_map
            base = xml_map[:-len("XMLs/FlattenedFile.xml")]
            for name in names:
                rel_name = name[len(base):] if name.startswith(base) else name
                low = name.lower()
                rel_low = rel_name.lower()
                if rel_low.startswith("images/") and not name.endswith("/"):
                    p = PurePosixPath(rel_name)
                    # prefer svg when the same stem exists in several formats
                    if img_key(p.stem) not in self.images or low.endswith(".svg"):
                        self.images[img_key(p.stem)] = name
                    continue
                if not (rel_low.startswith("xmls/") and rel_low.endswith(".xml")):
                    continue
                rel = rel_name[len("XMLs/"):]
                try:
                    root = ET.fromstring(z.read(name))
                except ET.ParseError as ex:
                    self.warn(f"could not parse {name}: {ex}")
                    continue
                if rel.lower() == "flattenedfile.xml":
                    self.flat = root
                    continue
                entry = (rel[:-4], root)
                self.by_file[rel] = entry
                if root.get("id"):
                    self.by_id[root.get("id")] = entry
                if root.tag in ("clause", "part", "specification"):
                    num = self.plain(root.find("sptc")) or self.plain(root.find("num"))
                    self.by_num.setdefault((root.tag, num), []).append(entry)
        if self.flat is None:
            raise SystemExit(f"{self.zip_path}: no XMLs/FlattenedFile.xml found - is this an NCC XML zip?")

    @staticmethod
    def _default_name(stem):
        """Remove the release suffix used by recent ABCB source ZIPs."""
        return re.sub(r"-v\d+(?:\.\d+)*$", "", stem, flags=re.IGNORECASE)

    def _load_contents_xml(self, z, contents_name, names):
        """Load the current self-contained ABCB XML export format."""
        self.source_xml = contents_name
        try:
            self.flat = ET.fromstring(z.read(contents_name))
        except ET.ParseError as ex:
            raise SystemExit(f"{self.zip_path}: could not parse {contents_name}: {ex}")

        parent = contents_name[:-len("contents.xml")]
        for name in names:
            rel_name = name[len(parent):] if name.startswith(parent) else name
            if rel_name.lower().startswith("images/") and not name.endswith("/"):
                p = PurePosixPath(rel_name)
                if img_key(p.stem) not in self.images or name.lower().endswith(".svg"):
                    self.images[img_key(p.stem)] = name

        for elem in self.flat.iter():
            if elem.get("id"):
                self.by_id[elem.get("id")] = (None, elem)
            if elem.tag in ("part", "specification", "clause"):
                number = self.plain(elem.find("sptc")) or elem.get("num") or self.plain(elem.find("num"))
                if number:
                    self.by_num.setdefault((elem.tag, number), []).append((None, elem))

        publishing_id = self.flat.get("publishing-id", "")
        if publishing_id in ("vol1", "vol2", "vol3"):
            volume_name = {"vol1": "one", "vol2": "two", "vol3": "three"}[publishing_id]
            self.name = f"ncc-{self.flat.get('publishing-year', '2025')}-volume-{volume_name}"
        elif publishing_id == "housing":
            self.name = f"ncc-{self.flat.get('publishing-year', '2025')}-abcb-housing-provisions"
        elif publishing_id == "livable":
            self.name = f"ncc-{self.flat.get('publishing-year', '2025')}-livable-housing-design"
        else:
            self.name = self._default_name(self.zip_path.stem)

    # ---- reference resolution -------------------------------------------

    def resolve(self, e):
        """Follow a conref. Returns (file stem or None, element holding the content)."""
        ref = e.get("conref")
        if not ref:
            href = e.get("href") or ""
            if href.startswith("#") and href[1:] in self.by_id:
                return self.by_id[href[1:]]
            return None, e
        ref_id = ref.rsplit("#", 1)[-1] if "#" in ref else ""
        hit = (self.by_id.get(ref_id) or self.by_id.get(e.get("id")) or
               self.by_file.get(ref.replace("\\", "/").split("/")[-1]))
        if hit:
            return hit
        if len(e.findall("*")) <= 4:
            label = squash(self.plain(e.find("sptc")) or self.plain(e.find("num")) + " " + self.plain(e.find("title")))
            self.warn(f"unresolved {e.tag} reference: {label.strip() or ref}")
            e.set("_unresolved", "1")
        return None, e

    def find_variation(self, kind, e, number, base_stem):
        """Find the state replacement for a clause/part.

        The href is usually a publishing-server asset id that is not in the zip,
        so match on number + state instead. Numbers repeat across volumes (the
        zip carries every volume's files) and some variation files lack the
        variation attribute, so candidates are ranked by file-name similarity.
        """
        href = (e.get("href") or "").replace("\\", "/").split("/")[-1]
        if href in self.by_file:
            return self.by_file[href]
        state = e.get("variation") or ""
        want = f"{base_stem or ''}-{state}".lower()
        cands = [c for c in self.by_num.get((kind, number), [])
                 if c[1].get("variation") == state or c[0].upper().endswith("-" + state)]
        if not cands:
            return None
        return max(cands, key=lambda c: difflib.SequenceMatcher(None, want, c[0].lower()).ratio())

    # ---- inline text -----------------------------------------------------

    def plain(self, e):
        """Text of an element with no markup (for titles, numbers, slugs)."""
        if e is None:
            return ""
        return squash(re.sub(r"\\([*|\\])", r"\1", self.inline(e, emphasis=False))).strip()

    def inline(self, e, emphasis=True, skip_blocks=False):
        out = [esc(e.text)]
        for c in e:
            if not (skip_blocks and c.tag in BLOCK_TAGS):
                out.append(self._inline_child(c, emphasis))
            out.append(esc(c.tail))
        return squash("".join(out))

    def _inline_child(self, c, emphasis):
        tag = c.tag
        if tag == TC + "delText" or tag in ("placeholder", "image", "title", "num", "meta") or is_deleted(c):
            return ""
        if tag == "xref":
            text = self.inline(c, emphasis)
            href = c.get("href") or ""
            if c.get("format") == "html" and href.startswith(("http://", "https://")) and text.strip():
                return f"[{text.strip()}]({href})"
            if emphasis and c.get("type") in ("abcb-glossentry", "glossterm"):
                return wrap("*", text)
            return text
        if tag == "a":
            text = self.inline(c, emphasis).strip()
            href = c.get("href") or ""
            if href.startswith(("http://", "https://")) and text:
                return f"[{text}]({href})"
            return text
        if tag in ("sup", "sub"):
            t = self.inline(c, emphasis).strip()
            table = SUP if tag == "sup" else SUB
            if t and all(ord(ch) in table for ch in t):
                return t.translate(table)
            return f"<{tag}>{t}</{tag}>" if t else ""
        if tag in ("b", "strong"):
            return wrap("**", self.inline(c, emphasis)) if emphasis else self.inline(c, emphasis)
        if tag in ("i", "em"):
            return wrap("*", self.inline(c, emphasis)) if emphasis else self.inline(c, emphasis)
        if tag in ("equation-inline", "equation-block"):
            eq = equation(c)
            return f"${eq}$" if eq else ""
        if tag == "signage":
            return wrap("**", self.inline(c, emphasis))
        return self.inline(c, emphasis)  # insText and anything unknown: keep the text

    # ---- block rendering -------------------------------------------------
    # Every block renderer returns a list of lines; "" separates blocks.

    def blocks(self, e, level, skip=()):
        lines = []
        for c in e:
            if c.tag in skip or is_deleted(c):
                continue
            lines += self.block(c, level)
        return lines

    def block(self, e, level):
        tag = e.tag
        fn = getattr(self, "b_" + tag.replace("-", "_"), None) if not tag.startswith("{") else None
        if fn:
            return fn(e, level)
        if tag in ("title", "num", "sptc", "archive-num", "meta", "placeholder", "related-links",
                   "glossBody", "glossterm", "image", "colspec") or tag.startswith("{"):
            return []
        self.warn(f"unhandled element <{tag}>")
        text = self.inline(e).strip()
        return [text, ""] if text else []

    def heading(self, level, text):
        return ["#" * min(level, 6) + " " + squash(text).strip(), ""]

    def b_p(self, e, level):
        text = self.inline(e).strip()
        return [text, ""] if text else []

    def b_signage(self, e, level):
        text = self.inline(e).strip()
        return [f"**{text}**", ""] if text else []

    def b_equation_block(self, e, level):
        eq = equation(e)
        return [f"$${eq}$$", ""] if eq else []

    def b_ol(self, e, level, parent_style=None, indent=""):
        return self._list(e, parent_style, indent) + [""]

    b_ul = b_ol

    def _list(self, e, parent_style, indent):
        oc = e.get("outputclass")
        if oc in ("alpha", "numbered"):
            style = oc
        elif e.tag == "ul":
            style = "bullet"
        else:
            style = NEXT_STYLE.get(parent_style, "alpha")
        lines, n = [], 0
        for li in e.findall("li"):
            if is_deleted(li):
                continue
            n += 1
            label = list_label(style, n)
            text = self.inline(li, skip_blocks=True).strip()
            lines.append(f"{indent}- {label + ' ' if label else ''}{text}".rstrip())
            for c in li:
                if c.tag in ("ol", "ul"):
                    lines += self._list(c, style, indent + "  ")
                elif c.tag in BLOCK_TAGS:
                    inner = self.block(c, 6)
                    while inner and not inner[-1]:
                        inner.pop()
                    lines += [""] + [(indent + "  " + ln) if ln else "" for ln in inner] + [""]
        return lines

    def quote(self, lines):
        while lines and not lines[-1]:
            lines = lines[:-1]
        return [("> " + ln) if ln else ">" for ln in lines] + [""]

    def b_callout(self, e, level):
        ct = e.find("callout-type")
        kind = (ct.get("ncc-info-type") or ct.get("info-type") or "") if ct is not None else ""
        label = CALLOUT.get(kind, kind.title() or "Note")
        title = self.plain(e.find("title"))
        if title and title.lower() != label.lower():
            label += f": {title}"
        return self.quote([f"**{label}**", ""] + self.blocks(e, level, skip=("callout-type", "title")))

    def b_callout_reference(self, e, level):
        target = self.by_id.get((e.get("reference") or "").rsplit("#", 1)[-1])
        if target:
            return self.blocks(target[1], level)
        self.warn(f"unresolved callout reference: {e.get('reference', '')}")
        return []

    def b_desc_note(self, e, level):
        name = "Figure Notes" if e.get("_figure") else "Table Notes"
        return [f"**{e.get('title') or name}**", ""] + self.blocks(e, level)

    def b_section(self, e, level):
        title = self.plain(e.find("title"))
        actual = next((c for c in e if c.tag in ("h2", "h3")), None)
        lines = self.heading(level, title) if title and actual is None else []
        return lines + self.blocks(e, level + 1, skip=("title",))

    b_spec_topic = b_section

    def b_content(self, e, level):
        return self.blocks(e, level)

    def b_h2(self, e, level):
        return self.heading(level, self.inline(e).strip()) if self.inline(e).strip() else []

    def b_h3(self, e, level):
        return self.heading(level, self.inline(e).strip()) if self.inline(e).strip() else []

    def b_resources(self, e, level):
        lines = [f"- [{squash(l.get('title') or l.get('href'))}]({l.get('href')})"
                 for l in e.findall("link") if l.get("href")]
        return lines + [""] if lines else []

    def b_intro_part(self, e, level):
        return self.blocks(e, level)

    # ---- tables ----------------------------------------------------------

    def _grid(self, tgroup, rows):
        cols = {c.get("colname"): i for i, c in enumerate(tgroup.findall("colspec"))}
        ncols = max(int(tgroup.get("cols") or 0), len(cols), 1)
        grid, carry = [], {}  # carry: column -> (rows remaining, text)
        for row in rows:
            cells, col = [None] * ncols, 0
            for entry in row.findall("entry"):
                while col < ncols and col in carry:
                    col += 1
                start = cols.get(entry.get("namest"), col)
                end = max(cols.get(entry.get("nameend"), start), start)
                text = self.inline(entry).strip()
                more = int(entry.get("morerows") or 0)
                for i in range(start, min(end, ncols - 1) + 1):
                    cells[i] = text
                    if more:
                        carry[i] = (more + 1, text)
                col = end + 1
            for i in list(carry):
                left, text = carry[i]
                if cells[i] is None:
                    cells[i] = text
                if left - 1 <= 0:
                    del carry[i]
                else:
                    carry[i] = (left - 1, text)
            grid.append([c or "" for c in cells])
        return grid

    def b_table(self, e, level):
        lines = []
        for tg in e.findall("tgroup"):
            head = self._grid(tg, tg.findall("thead/row"))
            body = self._grid(tg, tg.findall("tbody/row"))
            if not head and body:
                head, body = [body[0]], body[1:]
            if not head:
                continue
            header = []
            for col in zip(*head):  # merge multi-row headers column by column
                seen = []
                for t in col:
                    if t and t not in seen:
                        seen.append(t)
                header.append(" — ".join(seen))
            lines.append("| " + " | ".join(header) + " |")
            lines.append("|" + " --- |" * len(header))
            lines += ["| " + " | ".join(r) + " |" for r in body]
            lines.append("")
        if not lines and (e.find("thead") is not None or e.find("tbody") is not None):
            head = self._grid_html(e.find("thead"))
            body = self._grid_html(e.find("tbody"))
            if not head and body:
                head, body = [body[0]], body[1:]
            if head:
                ncols = max(len(head[0]), *(len(row) for row in head + body))
                head = [row + [""] * (ncols - len(row)) for row in head]
                body = [row + [""] * (ncols - len(row)) for row in body]
                header = []
                for col in zip(*head):
                    seen = []
                    for value in col:
                        if value and value not in seen:
                            seen.append(value)
                    header.append(" â€” ".join(seen))
                lines.append("| " + " | ".join(header) + " |")
                lines.append("|" + " --- |" * len(header))
                lines += ["| " + " | ".join(row) + " |" for row in body]
                lines.append("")
        return lines

    def _grid_html(self, section):
        """Render the HTML-like table rows used by current ABCB exports."""
        if section is None:
            return []
        rows, carry = [], {}
        for tr in section.findall("tr"):
            cells, col, pending = {}, 0, {}
            for index, (_, text) in carry.items():
                cells[index] = text
            for cell in list(tr):
                if cell.tag not in ("th", "td"):
                    continue
                while col in cells:
                    col += 1
                text = self.inline(cell).strip()
                colspan = max(1, int(cell.get("colspan") or 1))
                rowspan = max(1, int(cell.get("rowspan") or 1))
                for offset in range(colspan):
                    index = col + offset
                    cells[index] = text
                    if rowspan > 1:
                        pending[index] = (rowspan - 1, text)
                col += colspan
            width = max(cells, default=-1) + 1
            rows.append([cells.get(index, "") for index in range(width)])
            for index in list(carry):
                remaining, text = carry[index]
                if remaining <= 1:
                    del carry[index]
                else:
                    carry[index] = (remaining - 1, text)
            carry.update(pending)
        return rows

    def b_table_reference(self, e, level):
        _, src = self.resolve(e)
        num = self.plain(src.find("num")) or self.plain(e.find("num"))
        title = self.plain(src.find("title")) or self.plain(e.find("title"))
        state = src.get("variation") or src.get("state") or e.get("variation") or e.get("state")
        cap = " ".join(x for x in (state, "Table", num) if x)
        if "deliberately left blank" in title.lower():
            return []
        lines = [f"**{cap}{': ' + title if title else ''}**", ""]
        if src.tag != "table" and src.find("table") is None and src.find("table-variation") is None:
            if not src.get("_unresolved"):
                self.warn(f"table {num or title} has no content")
            lines += [MISSING.format("table"), ""]
        return lines + self.blocks(src, level)

    def b_table_variation(self, e, level):
        state = e.get("variation") or e.get("state") or "State"
        return self.quote([f"**{state} variation - replaces the table above**", ""] +
                          self.blocks(e, level, skip=("title",)))

    b_table_reference_variation = b_table_variation

    # ---- images ----------------------------------------------------------

    def _image_file(self, stem, src):
        cands = [stem] if stem else []
        for img in list(src.iter("image")) + list(src.iter("img")):
            base = (img.get("href") or img.get("src") or "").replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
            if base:
                cands += [base, "image-" + base]
        for c in cands:
            member = self.images.get(img_key(c))
            if member:
                return member
        return None

    def b_image_reference(self, e, level):
        stem, src = self.resolve(e)
        if any(p in " ".join(i.get("href") or "" for i in src.iter("image")) for p in ("cover-front", "cover-back")):
            return []
        num = self.plain(src.find("num")) or self.plain(e.find("num"))
        title = self.plain(src.find("title")) or self.plain(e.find("title"))
        state = src.get("variation") or src.get("state") or e.get("variation") or e.get("state")
        cap = " ".join(x for x in (state, "Figure", num) if x)
        cap += f": {title}" if title else ""
        img = src.find("image")
        if img is None:
            img = src.find("img")
        alt = squash(img.get("alt") if img is not None else "").strip()
        member = self._image_file(stem, src)
        lines, missing = [], None
        if member and member.lower().endswith(".svg"):
            out_name = slugify(PurePosixPath(member).stem, 120) + ".svg"
            self.used_images[out_name] = member
            lines += [f"![{cap.replace('[', '(').replace(']', ')')}]({IMG}{out_name})", ""]
        elif num or title or img is not None:
            self.warn(f"no SVG for {cap} ({member or 'image file not in zip'})")
            missing = MISSING.format("figure")
        if num or title:
            lines += [f"**{cap}**", ""]
        if missing:
            lines += [missing, ""]
        if alt and alt.lower() != title.lower():
            lines += [f"*Image description: {alt}*", ""]
        for d in src.findall("desc-note"):
            d.set("_figure", "1")
            lines += self.b_desc_note(d, level)
        return lines

    def b_image_reference_variation(self, e, level):
        return self.b_image_reference(e, level)

    def b_notice(self, e, level):
        text = self.inline(e).strip()
        return self.quote([text, ""]) if text else []

    # ---- clauses ---------------------------------------------------------

    def b_clauseref(self, e, level):
        return self.blocks(e, level)

    def b_clause(self, e, level):
        stem, src = self.resolve(e)
        state = src.get("variation") or src.get("state") or e.get("variation") or e.get("state")
        sptc = self.plain(src.find("sptc")) or self.plain(e.find("sptc"))
        title = self.plain(src.find("title")) or self.plain(e.find("title"))
        name = " ".join(x for x in (state, sptc, title) if x)
        if not name:  # broken reference: the file name is all that is left to identify it
            name = re.sub(r"^.*[:/]|\.xml$", "", e.get("conref") or "Unidentified clause")
        lines = self.heading(level, name)
        notes = []
        if state:
            notes.append(f"{state} variation")
        arch = self.plain(src.find("archive-num"))
        if arch:
            notes.append(f"Previously {arch}")
        if notes:
            lines += [f"*[{'; '.join(notes)}]*", ""]
        self._clause_num, self._clause_stem = sptc, stem
        if src.get("_unresolved"):
            lines += [MISSING.format("clause"), ""]
        # national text first, then the state replacements/deletions
        lines += self.blocks(src, level + 1, skip=("clause-variation",))
        for cv in src.findall("clause-variation"):
            self._clause_num, self._clause_stem = sptc, stem
            lines += self.b_clause_variation(cv, level + 1)
        return lines

    b_standard_clause = b_clause

    def b_subclause(self, e, level):
        num = self.plain(e.find("num")) or e.get("num", "")
        num = num.strip().strip("()")
        body = self.blocks(e, level)
        label = f"**({num})**" if num else ""
        state = e.get("variation") or e.get("state")
        vtype = (e.get("variation-type") or e.get("type") or "").upper()
        if state:
            what = {"REPLACE": "replaces", "INSERT": "inserts", "DELETE": "deletes"}.get(vtype, "varies")
            head = f"**{state} variation — {what} subclause{' (' + num + ')' if num else ''}**"
            if e.get("deleted-text"):
                body = [esc(e.get("deleted-text")), ""] + body
            return self.quote([head, ""] + self._prefix(label, body))
        return self._prefix(label, body)

    def b_subclause_variation(self, e, level):
        state = e.get("variation") or e.get("state") or "State"
        vtype = (e.get("variation-type") or e.get("type") or "").upper()
        num = self.plain(e.find("num")) or e.get("num", "")
        num = num.strip().strip("()")
        action = {"REPLACE": "replaces", "INSERT": "inserts", "DELETE": "deletes"}.get(vtype, "varies")
        label = f" subclause ({num})" if num else " subclause"
        body = self.blocks(e, level, skip=("title",))
        if e.get("variation-group"):
            body = [f"*[XML variation position: {e.get('variation-group')}]*", ""] + body
        if vtype == "DELETE":
            body = [esc(e.get("deleted-text") or ""), ""] + body
        return self.quote([f"**{state} variation — {action}{label}**", ""] + body)

    @staticmethod
    def _prefix(label, body):
        if not label:
            return body
        if body and body[0] and not body[0].lstrip().startswith(("-", "|", ">", "#", "!", "$$", "**(")):
            return [f"{label} {body[0]}"] + body[1:]
        return [label, ""] + body

    def b_clause_variation(self, e, level):
        state = e.get("variation") or e.get("state") or "State"
        vtype = (e.get("variation-type") or e.get("type") or "").upper()
        num = getattr(self, "_clause_num", "")
        if vtype == "DELETE":
            return self.quote([f"**{state} variation - clause deleted in {state}**", "",
                               esc(e.get("deleted-text") or "")] +
                              self.blocks(e, level, skip=("title",)))
        # Current ABCB ZIPs embed replacement text in the variation element.
        if list(e):
            action = "replaces" if vtype == "REPLACE" else "varies"
            return self.quote([f"**{state} variation - {num} {action} the national provision**", ""] +
                              self.blocks(e, level, skip=("title",)))
        hit = self.find_variation("clause", e, num, getattr(self, "_clause_stem", None))
        if hit and hit[1].get("id") in self.in_map:
            return self.quote([f"**{state} variation** - {num} is replaced in {state}; "
                               f"see **{state} {num}** in this Part.", ""])
        if hit:
            keep = self._clause_num
            inner = self.blocks(hit[1], 6)
            self._clause_num = keep
            return self.quote([f"**{state} variation - {state} {num} replaces {num} in {state}**", ""] + inner)
        self.warn(f"{state} replacement for clause {num} not found in zip")
        return self.quote([f"**{state} variation** - {num} is replaced in {state} "
                           "(replacement text not present in this download).", ""])

    def b_intro_part_reference(self, e, level):
        target = self.by_id.get((e.get("reference") or "").rsplit("#", 1)[-1])
        if target:
            return self.blocks(target[1], level)
        self.warn(f"unresolved intro part reference: {e.get('reference', '')}")
        return []

    # ---- parts, specifications, pages ------------------------------------

    def _structure_title(self, e):
        num = self.plain(e.find("num")) or e.get("num", "")
        title = self.plain(e.find("title")) or e.get("title", "")
        state = e.get("variation") or e.get("state")
        kind = {"part": "Part", "specification": "Specification", "schedule": "Schedule"}.get(e.tag, "")
        if e.tag == "ncc-section" and e.get("type") == "schedule":
            kind = "Schedule"
        if state and title.lower().startswith(state.lower() + " "):
            state = ""
        if e.tag == "page" or num.lower().startswith(kind.lower()) or title.lower().startswith(kind.lower()):
            kind = ""
        return " ".join(x for x in (state, kind, num, title) if x)

    def b_part(self, e, level):
        lines = self.heading(level, self._structure_title(e))
        if e.get("variation"):
            lines += [f"*[{e.get('variation')} variation]*", ""]
        # intro text lives in the part's own file, not always in the map
        own = self.by_id.get(e.get("id"))
        self._part_stem = own[0] if own else None
        if own and e.find("intro-part") is None:
            for c in own[1]:
                if c.tag in ("intro-part", "callout", "p"):
                    lines += self.block(c, level + 1)
        self._part_num = self.plain(e.find("num")) or e.get("num", "")
        return lines + self.blocks(e, level + 1)

    b_specification = b_part
    b_page = b_part
    # Schedules are peer-level document units in current NCC contents.xml
    # exports, just like Parts and Specifications. In particular, Schedule 1
    # carries the defined terms used throughout the Code.
    b_schedule = b_part

    def b_ncc_section(self, e, level):
        """Render a contents section, including schedules and their variations."""
        num = e.get("num", "")
        title = self.plain(e.find("title"))
        kind = "Schedule" if e.get("type") == "schedule" else ""
        state = e.get("state") or ""
        if state and title.lower().startswith(state.lower() + " "):
            state = ""
        name = " ".join(x for x in (state, kind, num, title) if x)
        return self.heading(level, name) + self.blocks(e, level + 1, skip=("title",))

    def b_ncc_glossary(self, e, level):
        label = {"Abbreviation": "Abbreviations", "Symbols": "Symbols", "Glossary": "Glossary"}.get(
            e.get("type"), e.get("type", "Glossary"))
        return self.heading(level, label) + self.blocks(e, level + 1)

    def _schedule_entry(self, e, level, kind):
        state = e.get("state") or ""
        num = e.get("num") or ""
        title = self.plain(e.find("title"))
        name = " ".join(x for x in (state, kind, num, title) if x)
        lines = self.heading(level, name)
        for v in e:
            if v.tag != "variation":
                continue
            tag = v.get("tag") or "provision"
            ref = v.get("reference") or v.get("href") or ""
            target = self.by_id.get(ref.rsplit("#", 1)[-1])
            clause = v.get("sptc") or v.get("num") or ""
            action = (v.get("type") or "varies").lower()
            lines.append(f"- {clause}: {action} {tag}".rstrip())
            if target:
                lines += self.blocks(target[1], level + 1)
            else:
                lines.append("")
        return lines

    def b_schedule_part(self, e, level):
        return self._schedule_entry(e, level, "Part")

    def b_schedule_spec(self, e, level):
        return self._schedule_entry(e, level, "Specification")

    def _schedule_part_variation(self, e, level, kind):
        state = e.get("state") or ""
        num = e.get("num") or ""
        title = self.plain(e.find("title"))
        action = (e.get("type") or "varies").lower()
        lines = self.heading(level, " ".join(x for x in (state, kind, num, title) if x)) + [
            f"**{state} variation — {action} {kind.lower()} {num}**", ""]
        ref = e.get("reference") or ""
        target = self.by_id.get(ref.rsplit("#", 1)[-1])
        if target:
            lines += self.blocks(target[1], level + 1)
        else:
            lines += self.blocks(e, level + 1, skip=("title",))
        return lines

    def b_schedule_part_variation(self, e, level):
        return self._schedule_part_variation(e, level, "Part")

    def b_schedule_spec_variation(self, e, level):
        return self._schedule_part_variation(e, level, "Specification")

    def b_schedule_referenced_document(self, e, level):
        state = e.get("state") or ""
        action = (e.get("type") or "varies").lower()
        title = self.plain(e.find("title")) or "Referenced documents"
        lines = self.heading(level, " ".join(x for x in (state, title) if x)) + [
            f"**{state} variation — {action} referenced documents**", ""]
        target = self.by_id.get((e.get("reference") or "").rsplit("#", 1)[-1])
        if target:
            lines += self.blocks(target[1], level + 1)
        return lines

    def b_subtopic(self, e, level):
        kind = e.get("subtopic-type") or ""
        return self.heading(level, SUBTOPIC.get(kind, kind.title())) + self.blocks(e, level + 1)

    def b_part_variation(self, e, level):
        state = e.get("variation") or e.get("state") or "State"
        vtype = (e.get("variation-type") or e.get("type") or "").upper()
        kind = "specification" if e.tag.startswith("specification") else "part"
        num = e.get("num") or getattr(self, "_part_num", "")
        if vtype == "DELETE" or e.get("deleted-text"):
            return self.quote([f"**{state} variation - this {kind.title()} does not apply in {state}**", "",
                               esc(e.get("deleted-text") or "")] + self.blocks(e, level, skip=("title",)))
        # Current ABCB ZIPs embed replacement text in the variation element.
        if list(e):
            return self.quote([f"**{state} variation - replacement for {kind.title()} {num} in {state}**", ""] +
                              self.blocks(e, level, skip=("title",)))
        hit = self.find_variation(kind, e, num, getattr(self, "_part_stem", None))
        if hit and hit[1].get("id") in self.in_map:
            return self.quote([f"**{state} variation** - this {kind.title()} is replaced in {state}; "
                               f"see **{state} {kind.title()} {num}**."])
        if hit:
            keep = self._part_num
            inner = self.blocks(hit[1], level)
            self._part_num = keep
            return self.heading(level, f"{state} variation - replacement for {kind.title()} {num} in {state}") + inner
        self.warn(f"{state} replacement for {kind} {num} not found in zip")
        return self.quote([f"**{state} variation** - this {kind.title()} is replaced in {state} "
                           "(replacement text not present in this download)."])

    b_specification_variation = b_part_variation

    # ---- glossary --------------------------------------------------------

    def b_abcb_glossentry(self, e, level):
        src = e if e.find("glossdef") is not None else self.by_id.get(e.get("id"), (None, e))[1]
        term = self.inline(src.find("glossterm"), emphasis=False).strip() if src.find("glossterm") is not None else ""
        if not term:
            return []
        alts = [self.plain(a) for a in src.iter() if a.tag in ("glossAcronym", "glossAbbreviation")]
        head = f"**{term}**" + (f" ({', '.join(a for a in alts if a)})" if any(alts) else "")
        if src.get("variation"):
            head += f" [{src.get('variation')} only]"
        lines = []
        for i, d in enumerate(src.findall("glossdef")):
            body = self.blocks(d, level)
            if d.get("variation"):
                lines += self.quote([f"**{d.get('variation')} variation — replaces this definition**", ""] + body)
            elif i == 0 and body and body[0] and not body[0].startswith(("-", "|", ">", "!")):
                lines += [f"{head}: {body[0]}"] + body[1:]
                head = None
            else:
                lines += body
        if head:
            lines = [head, ""] + lines
        return lines

    b_glossentry = b_abcb_glossentry

    def b_glossentry_variation(self, e, level):
        state = e.get("state") or e.get("variation") or "State"
        lines = self.b_abcb_glossentry(e, level)
        return self.quote([f"**{state} variation — definition**", ""] + lines)

    def b_glossref(self, e, level):
        lines = []
        hit = self.by_id.get(e.get("id")) or self.by_file.get((e.get("href") or "").split("/")[-1])
        if hit and hit[1].tag == "abcb-glossentry":
            lines += self.b_abcb_glossentry(hit[1], level)
        for c in e.findall("glossref"):
            lines += self.b_glossref(c, level)
        return lines

    def b_abcb_map(self, e, level):
        return self.heading(level, self.plain(e.find("title"))) + self.blocks(e, level + 1)

    def b_topicref(self, e, level):
        return []

    # ---- document assembly -----------------------------------------------

    def chunks(self):
        """Yield (section heading, element) for each part-sized unit, in order."""
        if self.flat.tag in ("ncc-volume", "ncc-standard"):
            for group in self.flat.findall("ncc-section"):
                nav = self.plain(group.find("title"))
                num = group.get("num", "").strip()
                if group.get("type") == "schedule":
                    yield "Schedules", group
                    continue
                section = " ".join(x for x in (num, nav) if x)
                if not num and nav.lower() in ("front matter", "preface"):
                    section = "Front matter"
                for child in group:
                    if child.tag in ("part", "specification", "schedule", "page", "part-variation",
                                     "specification-variation", "abcb-map"):
                        yield section, child
            return

        # Legacy flattened XML map layout.
        for group in self.flat:
            if group.tag not in ("topichead", "topicset"):
                continue
            nav = squash(group.get("navtitle") or "").strip()
            num = squash(group.get("section-num") or "").strip()
            if num and num[0].isdigit():
                num = "Section " + num
            section = " ".join(x for x in (num, nav) if x)
            for child in group:
                if child.tag == "page" and (child.get("frontCoverImagePage") or child.get("backCoverImagePage")):
                    continue
                if child.tag in ("part", "specification", "schedule", "page", "abcb-map"):
                    yield section, child

    def source_metadata(self):
        """Keep raw filtering attributes without assigning applicability semantics."""
        roots = [(self.source_xml, self.flat)]
        xml_folder = str(PurePosixPath(self.source_xml).parent)
        roots += [(f"{xml_folder}/{name}", root) for name, (_, root) in self.by_file.items()]
        records, seen = [], set()
        for source_file, root in roots:
            for elem in root.iter():
                if id(elem) in seen:
                    continue
                seen.add(id(elem))
                attributes = {key: elem.get(key) for key in ("building", "climate") if elem.get(key) is not None}
                if not attributes:
                    continue
                records.append({
                    "source_file": source_file,
                    "element": elem.tag,
                    "id": elem.get("id"),
                    "reference": self.plain(elem.find("sptc")) or elem.get("sptc") or elem.get("num"),
                    "state": elem.get("state") or elem.get("variation"),
                    "attributes": attributes,
                })
        return {
            "source_archive": self.zip_path.name,
            "notice": "Raw XML attributes retained for provenance only. Their inclusion/exclusion semantics are unverified. Do not use these values to determine building-class or climate applicability; read the provisions and their qualifying material.",
            "records": records,
        }

    def build(self, out_root):
        out = Path(out_root) / self.name
        if out.exists():
            if any(out.iterdir()) and not (out / MARKER).exists():
                raise SystemExit(f"{out} exists and was not created by this script; move it or pick another -o")
            shutil.rmtree(out)
        (out / "parts").mkdir(parents=True)
        (out / MARKER).write_text("Regenerated by ncc_to_md.py - this folder is deleted and rebuilt on each run.\n")
        (out / "source-metadata.json").write_text(
            json.dumps(self.source_metadata(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        title = self.plain(self.flat.find("title")) or self.name
        year = self.flat.get("publishing-year") or ""
        source = f"{title}{' (' + year + ')' if year and year not in title else ''}"
        index = [f"# {title} contents", ""]
        last_section, count = None, 0
        for section, elem in self.chunks():
            if section != last_section:
                index += ["", f"## {section or 'Front matter'}", ""]
                last_section = section
            count += 1
            head = self._structure_title(elem) if elem.tag != "abcb-map" else self.plain(elem.find("title"))
            fname = f"{count:03d}-{slugify(head)}.md"
            body = self.block(elem, 1)
            crumb = f"*{source}{' › ' + section if section else ''}*"
            self._write(out / "parts" / fname, body[:2] + [crumb, ""] + body[2:], "../images/")
            index.append(f"- [{head}](parts/{fname})")
        self._write(out / "index.md", index, "images/")

        if self.used_images:
            (out / "images").mkdir()
            with zipfile.ZipFile(self.zip_path) as z:
                for out_name, member in self.used_images.items():
                    (out / "images" / out_name).write_bytes(z.read(member))
        if self.warnings:
            (out / "conversion-warnings.txt").write_text(
                "Gaps found while converting " + self.zip_path.name + ". Each is also marked inline with a\n"
                "'Conversion note' in the markdown.\n\n"
                + "\n".join("- " + w for w in dict.fromkeys(self.warnings)) + "\n", encoding="utf-8")
        return out, count

    @staticmethod
    def _write(path, lines, img_prefix):
        text = "\n".join(lines).replace(IMG, img_prefix)
        text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
        text = re.sub(r"[ \t]+\n", "\n", text)
        path.write_text(text, encoding="utf-8")


INSTRUCTIONS = """# Reading these NCC files (instructions for AI agents)

This folder holds the Australian National Construction Code (NCC) converted from
the ABCB's XML downloads to Markdown by `ncc_to_md.py`. It is a conversion, not
the authoritative text: for anything that matters, cite the clause number so a
person can check it against the published NCC at ncc.abcb.gov.au.

## Volumes in this folder

{volumes}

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
  Schedule 1 before relying on the everyday meaning: {glossaries}. Abbreviations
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
"""


def write_instructions(out_root):
    """Write AGENTS.md covering every converted volume in the output folder."""
    out_root = Path(out_root)
    volumes, glossaries = [], []
    for d in sorted(p for p in out_root.iterdir() if (p / MARKER).exists()):
        index = d / "index.md"
        title = d.name
        if index.exists():
            title = index.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").replace(" — contents", "")
        volumes.append(f"- `{d.name}/` — {title}")
        glossaries += [f"`{d.name}/parts/{g.name}`" for g in sorted((d / "parts").glob("*-Glossary.md"))]
    text = INSTRUCTIONS.format(volumes="\n".join(volumes),
                               glossaries=", ".join(glossaries) or "the Glossary part file")
    (out_root / "AGENTS.md").write_text(text, encoding="utf-8")


def is_source_zip(path):
    """Return whether a ZIP contains a converter-supported NCC XML document."""
    try:
        with zipfile.ZipFile(path) as z:
            return any(PurePosixPath(name).name.lower() == "contents.xml" or
                       name.lower().endswith("/xmls/flattenedfile.xml") or
                       name.lower() == "xmls/flattenedfile.xml"
                       for name in z.namelist())
    except (OSError, zipfile.BadZipFile):
        return False


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Convert NCC XML zip downloads to Markdown.")
    ap.add_argument("zips", nargs="*", type=Path, help="zip files (default: every *.zip beside this script)")
    ap.add_argument("-o", "--out", type=Path, default=here / "markdown", help="output folder (default: ./markdown)")
    ap.add_argument("-v", "--verbose", action="store_true", help="list every warning")
    args = ap.parse_args()

    zips = args.zips or [p for p in sorted(here.glob("*.zip")) if is_source_zip(p)]
    if not zips:
        raise SystemExit(f"no supported NCC source ZIP files found in {here}")
    for zp in zips:
        vol = Volume(zp)
        out, count = vol.build(args.out)
        print(f"{zp.name}: {count} part files, {len(vol.used_images)} images -> {out}")
        if vol.warnings:
            uniq = list(dict.fromkeys(vol.warnings))
            print(f"  {len(uniq)} warning(s){'' if args.verbose else ' (use -v to list all)'}")
            for w in uniq if args.verbose else uniq[:5]:
                print(f"    - {w}")
    write_instructions(args.out)
    print(f"instructions for AI agents -> {args.out / 'AGENTS.md'}")


if __name__ == "__main__":
    sys.exit(main())
