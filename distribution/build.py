#!/usr/bin/env python3
"""Build the static NCC search site and per-volume AI download bundles."""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import zipfile
import os
import xml.etree.ElementTree as ET
from collections import Counter
from functools import lru_cache
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
MARKDOWN = ROOT / "markdown"
OUTPUT = ROOT / "dist"
VERSION_FILE = ROOT / "distribution" / "content-version.json"
MCP_RELEASE_FILE = ROOT / "distribution" / "mcp-release.json"
ASSISTANT_GUIDANCE_FILE = ROOT / "distribution" / "assistant-guidance.json"
DEFAULT_REPO_URL = "https://github.com/Pareido1ia/ncc_ai"
FIGURE_IMAGE = re.compile(r"!\[([^\]\r\n]*)\]\(\.\./images/([a-zA-Z0-9_.-]+\.svg)\)")
VOLUME_NAMES = {
    "ncc-2025-abcb-housing-provisions": "ABCB Housing Provisions",
    "ncc-2025-livable-housing-design": "Livable Housing Design",
    "ncc-2025-volume-one": "NCC 2025 Volume One",
    "ncc-2025-volume-two": "NCC 2025 Volume Two",
    "ncc-2025-volume-three": "NCC 2025 Volume Three",
}


def github_repo_url() -> str:
    try:
        remote = subprocess.check_output(
            ["git", "remote", "get-url", "origin"], cwd=ROOT, text=True
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""
    remote = re.sub(r"\.git$", "", remote)
    if remote.startswith("git@github.com:"):
        remote = "https://github.com/" + remote.removeprefix("git@github.com:")
    return remote.rstrip("/") if remote.startswith("https://github.com/") else ""


def figure_links(text: str, volume_id: str, first_line: int = 1) -> list[dict]:
    return [
        {"caption": match[1], "href": f"source/{volume_id}/images/{match[2]}", "line": number}
        for number, line in enumerate(text.splitlines(), first_line)
        for match in FIGURE_IMAGE.finditer(line)
    ]


def sections(path: Path, volume: str) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    title = path.stem
    current_heading = title
    current_line = 1
    collected: list[str] = []
    result: list[dict] = []

    def add_section() -> None:
        body = "\n".join(collected).strip()
        if not body:
            return
        rel = path.relative_to(MARKDOWN).with_suffix(".html").as_posix()
        href = f"source/{rel}#L{current_line}"
        result.append({
            "volume": volume,
            "file": path.name,
            "heading": current_heading,
            "href": href,
            "text": body,
            "figures": figure_links(body, path.relative_to(MARKDOWN).parts[0], current_line),
        })

    for number, line in enumerate(lines, start=1):
        if line.startswith("#"):
            add_section()
            current_heading = line.lstrip("# ").strip() or title
            current_line = number
            collected = [line]
        else:
            collected.append(line)
    add_section()
    return result


@lru_cache(maxsize=None)
def svg_dimensions(path: Path) -> tuple[int, int] | None:
    """Reserve the SVG's intrinsic size before a lazy-loaded image arrives."""
    try:
        view_box = ET.parse(path).getroot().get("viewBox", "").replace(",", " ").split()
        if len(view_box) == 4:
            width, height = float(view_box[2]), float(view_box[3])
            if width > 0 and height > 0:
                return max(1, round(width)), max(1, round(height))
    except (OSError, ET.ParseError, ValueError, OverflowError):
        pass
    return None


def render_markdown(text: str, images: Path | None = None) -> str:
    """Render source with line anchors on headings and clickable figures."""
    anchored = []
    for number, line in enumerate(text.splitlines(), start=1):
        anchor_added = False
        if re.match(r"^#{1,6}\s", line):
            line = f"{line} {{#L{number}}}"
            anchor_added = True

        def link_figure(match: re.Match) -> str:
            nonlocal anchor_added
            anchor = "" if anchor_added else f' id="L{number}"'
            anchor_added = True
            source = html.escape(f"../images/{match[2]}", quote=True)
            caption = html.escape(match[1], quote=True)
            size = svg_dimensions(images / match[2]) if images else None
            dimensions = f' width="{size[0]}" height="{size[1]}"' if size else ""
            return (f'<a{anchor} class="figure-link" href="{source}" target="_blank" rel="noopener">'
                    f'<img src="{source}" alt="{caption}"{dimensions} loading="lazy"></a>')

        line = FIGURE_IMAGE.sub(link_figure, line)
        anchored.append(line)
    body = markdown.markdown(
        "\n".join(anchored),
        extensions=["tables", "attr_list", "fenced_code", "footnotes", "sane_lists", "toc"],
        output_format="html5",
    )
    # Internal Markdown links should stay within the rendered reader pages.
    body = re.sub(r'(href="[^"#]+)\.md((?:#[^"]*)?")', r"\1.html\2", body)
    return re.sub(r"(<table\b[^>]*>.*?</table>)", r'<div class="table-wrap">\1</div>', body, flags=re.DOTALL)


@lru_cache(maxsize=None)
def clause_headings(path: Path) -> tuple[tuple[int, str], ...]:
    text = path.read_text(encoding="utf-8-sig")
    result = []
    for number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^#{2,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            label = re.sub(r"[*_`~]", "", match.group(1)).strip()
            if re.match(r"^(?:[A-Z]+\d+[A-Z]+\d+|\d+(?:\.\d+)+[a-z]?)", label, re.I):
                result.append((number, label))
    return tuple(result)


@lru_cache(maxsize=None)
def contents_entries(index: Path) -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...]:
    sections = []
    section_name = "Other sections"
    section_links = []
    for line in index.read_text(encoding="utf-8-sig").splitlines():
        heading = re.match(r"^##\s+(.+)$", line)
        if heading:
            if section_links:
                sections.append((section_name, tuple(section_links)))
            section_name = re.sub(r"[*_`~]", "", heading.group(1)).strip()
            section_links = []
            continue
        link = re.match(r"^- \[([^]]+)\]\(([^)]+\.md)\)", line)
        if link:
            section_links.append((link.group(1), link.group(2)))
    if section_links:
        sections.append((section_name, tuple(section_links)))
    return tuple(sections)


def render_browse_nav(volume_folders: list[Path], current_folder: Path, current_file: Path) -> str:
    """Render a volume picker and the section/part/clause trees."""
    volumes = []
    options = []
    for folder in volume_folders:
        current_volume = folder == current_folder
        title = VOLUME_NAMES.get(folder.name, folder.name.replace("-", " ").title())
        index = folder / "index.md"
        options.append(
            f'<option value="{html.escape(folder.name, quote=True)}"'
            f'{" selected" if current_volume else ""}>{html.escape(title)}</option>'
        )
        sections_html = []
        for section_name, entries in contents_entries(index):
            section_active = any((folder / path).resolve() == current_file.resolve() for _, path in entries)
            items = []
            for label, relative_file in entries:
                file = folder / relative_file
                active_file = file.resolve() == current_file.resolve()
                href = Path(os.path.relpath(
                    file, current_file.parent
                )).as_posix().replace(".md", ".html")
                clauses = clause_headings(file)
                clause_list = ""
                if clauses:
                    clause_items = "".join(
                        f'<li><a href="{html.escape(href, quote=True)}#L{line}">{html.escape(label)}</a></li>'
                        for line, label in clauses
                    )
                    clause_list = f"<ul>{clause_items}</ul>"
                    items.append(
                        f'<li><details class="reader-part"{" open" if active_file else ""}>'
                        f'<summary><a href="{html.escape(href, quote=True)}"'
                        f'{" aria-current=page" if active_file else ""}>{html.escape(label)}</a></summary>{clause_list}</details></li>'
                    )
                else:
                    items.append(
                        f'<li class="reader-leaf"><a href="{html.escape(href, quote=True)}"'
                        f'{" aria-current=page" if active_file else ""}>{html.escape(label)}</a></li>'
                    )
            sections_html.append(
                f'<li><details class="reader-section"{" open" if section_active else ""}>'
                f'<summary>{html.escape(section_name)}</summary><ul>{"".join(items)}</ul></details></li>'
            )

        index_href = Path(os.path.relpath(index, current_file.parent)).as_posix().replace(".md", ".html")
        contents_link = (
            f'<li class="reader-leaf reader-volume-contents"><a href="{html.escape(index_href, quote=True)}"'
            f'{" aria-current=page" if index.resolve() == current_file.resolve() else ""}>Volume contents</a></li>'
        )
        volumes.append(
            f'<div class="reader-volume-tree" data-volume-tree="{html.escape(folder.name, quote=True)}"'
            f'{"" if current_volume else " hidden"}><ul>{contents_link}{"".join(sections_html)}</ul></div>'
        )
    return (
        '<nav class="reader-browse" aria-label="Browse NCC">'
        '<div class="reader-volume-picker"><label for="reader-volume-select">Browse a volume</label>'
        '<select id="reader-volume-select" aria-controls="reader-volume-trees">'
        + "".join(options)
        + '</select></div><div id="reader-volume-trees">'
        + "".join(volumes)
        + '</div></nav>'
    )


def render_footer(template: str, repo_url: str, home_href: str) -> str:
    return template.replace("{{REPO_URL}}", html.escape(repo_url, quote=True)).replace(
        "{{HOME_HREF}}", html.escape(home_href, quote=True)
    )


def render_source_basis(content_version: dict, version: str | None) -> str:
    edition = html.escape(content_version["edition"])
    source = html.escape(content_version["source"])
    if version is None:
        return f"{edition} · {source} · versions vary by volume"
    label = f"{source} {html.escape(version)}"
    url = content_version.get("source_package_urls", {}).get(version)
    if url:
        label = f'<a href="{html.escape(url, quote=True)}">{label}</a>'
    return f"{edition} · {label}"


def format_project_instructions(guidance: dict) -> str:
    restriction = "\n\n".join(guidance["source_restriction"])
    tools = "\n".join(f"- `{name}`: {description}" for name, description in guidance["tools"].items())
    workflow = "\n".join(f"{number}. {step}" for number, step in enumerate(guidance["research_workflow"], 1))
    answers = "\n".join(f"- {requirement}" for requirement in guidance["answer_requirements"])
    return "\n\n".join([
        guidance["setup"],
        guidance["introduction"],
        guidance["scope"],
        "# Source restriction\n\n" + restriction,
        "# Tools\n\n" + tools,
        "# Research workflow\n\n" + workflow,
        "# Answer requirements\n\n" + answers,
    ]) + "\n"


def render_mcp_release(release: dict) -> str:
    releases = [release, *release.get("history", [])]
    release_markup = []
    for index, item in enumerate(releases):
        version = html.escape(item["version"])
        date = html.escape(item["date"], quote=True)
        changes = "".join(f"<li>{html.escape(change)}</li>" for change in item["changes"])
        release_markup.append(
            f'<details class="release-entry"{" open" if index == 0 else ""}>'
            f'<summary><strong>Version {version}</strong> · <time datetime="{date}">{date}</time></summary>'
            f'<ul>{changes}</ul></details>'
        )
    tools = ", ".join(f"<code>{html.escape(name)}</code>" for name in release["tools"])
    refresh = release["refresh"]
    return f'''<div class="release-history">{"".join(release_markup)}</div>
<p>{html.escape(refresh["when"])}</p>
<details class="setup-option">
  <summary><h3 id="mcp-refresh-heading">Available tools and how to refresh</h3></summary>
  <div class="setup-option-content">
    <p><strong>Available tools:</strong> {tools}.</p>
    <p><strong>ChatGPT:</strong> {html.escape(refresh["chatgpt"])}</p>
    <p><strong>Other AI apps:</strong> {html.escape(refresh["other_clients"])}</p>
    <p>The MCP release version describes the tools. NCC source versions are listed separately; updating the source text alone does not normally require a tool refresh.</p>
  </div>
</details>'''


def write_reader_pages(
    site: Path, repo_url: str, footer_template: str, volume_folders: list[Path], content_version: dict
) -> None:
    source_root = site / "source"
    for folder in volume_folders:
        source_basis = render_source_basis(content_version, content_version["source_package_versions"][folder.name])
        target_volume = source_root / folder.name
        images = folder / "images"
        if images.is_dir():
            shutil.copytree(images, target_volume / "images", dirs_exist_ok=True)
        for source_file in sorted(folder.rglob("*.md")):
            relative = source_file.relative_to(folder).with_suffix(".html")
            target = target_volume / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            original = source_file.read_text(encoding="utf-8-sig")
            rendered = render_markdown(original, images)
            browse = render_browse_nav(volume_folders, folder, source_file)
            style_href = Path(os.path.relpath(site / "styles.css", target.parent)).as_posix()
            theme_href = style_href.replace("styles.css", "theme.js")
            favicon_href = Path(os.path.relpath(site / "favicon.svg", target.parent)).as_posix()
            search_href = Path(os.path.relpath(site / "index.html", target.parent)).as_posix()
            footer = render_footer(footer_template, repo_url or DEFAULT_REPO_URL, search_href)
            html = f'''<!doctype html>
<html lang="en-AU" class="reader-page"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{source_file.stem}</title>
<link rel="icon" href="{favicon_href.replace('.svg', '.ico')}" sizes="32x32">
<link rel="icon" href="{favicon_href}" type="image/svg+xml" sizes="any">
<script src="{theme_href}"></script><link rel="stylesheet" href="{style_href}"><script src="{style_href.replace('styles.css', 'reader.js')}" defer></script></head>
<body><a class="skip-link" href="#content">Skip to NCC text</a>
<header class="reader-header">
  <nav aria-label="Reader navigation">
    <a href="{search_href}">← Back to NCC search</a>
  </nav>
</header>
<div class="reader-layout"><aside class="reader-sidebar">{browse}</aside><main id="content" class="markdown-body">{rendered}</main></div>
{footer}</body></html>'''
            html = html.replace(
                "</header>",
                f"<button class=\"theme-toggle\" type=\"button\" data-theme-toggle aria-label=\"Switch to dark mode\" title=\"Switch to dark mode\"><svg class=\"theme-icon\" aria-hidden=\"true\" viewBox=\"0 0 24 24\" focusable=\"false\"><path d=\"M20.2 15.5A8.5 8.5 0 0 1 8.5 3.8 8.5 8.5 0 1 0 20.2 15.5Z\"/></svg></button></header><p class=\"source-version reader-version\">Content basis: {source_basis}</p>",
                1,
            )
            target.write_text(html, encoding="utf-8")


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-url", help="GitHub repository URL for project and licence links")
    args = parser.parse_args()
    volume_order = {name: index for index, name in enumerate((
        "ncc-2025-volume-one", "ncc-2025-volume-two", "ncc-2025-volume-three",
        "ncc-2025-abcb-housing-provisions", "ncc-2025-livable-housing-design",
    ))}
    volume_folders = sorted(
        (p for p in MARKDOWN.iterdir() if p.is_dir()),
        key=lambda path: volume_order.get(path.name, len(volume_order)),
    )
    content_version = json.loads(VERSION_FILE.read_text(encoding="utf-8"))
    mcp_release = json.loads(MCP_RELEASE_FILE.read_text(encoding="utf-8"))
    mcp_release_markup = render_mcp_release(mcp_release)
    assistant_guidance = json.loads(ASSISTANT_GUIDANCE_FILE.read_text(encoding="utf-8"))
    project_instructions = format_project_instructions(assistant_guidance)
    volume_versions = content_version["source_package_versions"]
    volume_ids = {folder.name for folder in volume_folders}
    if not volume_ids or volume_ids != volume_versions.keys():
        raise SystemExit(
            "Source versions must match the Markdown volume folders. "
            f"Missing versions: {', '.join(sorted(volume_ids - volume_versions.keys())) or 'none'}. "
            f"Unknown volumes: {', '.join(sorted(volume_versions.keys() - volume_ids)) or 'none'}."
        )
    for slug, version in volume_versions.items():
        if not isinstance(version, str) or not re.fullmatch(r"v\d+(?:\.\d+)*", version):
            raise SystemExit(f"Invalid source version for {slug}: {version!r}. Use a label such as v1.2.")
    distinct_versions = set(volume_versions.values())
    if len(distinct_versions) == 1:
        # Keep the common version for clients that display only one value.
        content_version["source_package_version"] = next(iter(distinct_versions))
    else:
        content_version.pop("source_package_version", None)

    out = OUTPUT
    site = out / "site"
    downloads = site / "downloads"
    data = site / "data"
    if out.exists():
        shutil.rmtree(out)
    data.mkdir(parents=True)
    shutil.copyfile(MCP_RELEASE_FILE, data / "mcp-release.json")
    (data / "ncc-ai-project-instructions.txt").write_text(project_instructions, encoding="utf-8")
    downloads.mkdir(parents=True)
    shutil.copytree(ROOT / "distribution" / "site", site, dirs_exist_ok=True)

    repo_url = (args.repo_url or github_repo_url()).rstrip("/")
    footer_template = (ROOT / "distribution" / "footer.html").read_text(encoding="utf-8").strip()
    homepage = site / "index.html"
    home_markup = homepage.read_text(encoding="utf-8")
    source_basis = render_source_basis(content_version, content_version.get("source_package_version"))
    home_markup = home_markup.replace("{{SOURCE_BASIS}}", source_basis)
    home_markup = home_markup.replace("{{MCP_RELEASE}}", mcp_release_markup)
    home_markup = home_markup.replace("{{PROJECT_INSTRUCTIONS}}", html.escape(project_instructions))
    home_markup = home_markup.replace("{{REPO_URL}}", html.escape(repo_url or DEFAULT_REPO_URL, quote=True))
    homepage.write_text(
        home_markup.replace("{{SITE_FOOTER}}", render_footer(footer_template, repo_url or DEFAULT_REPO_URL, "")),
        encoding="utf-8"
    )
    bundle_readme = (ROOT / "distribution" / "BUNDLE-README.md").read_text(encoding="utf-8")
    volumes = []
    mcp_entries = []
    mcp_postings = {}
    for folder in volume_folders:
        slug = folder.name
        version_label = volume_versions[slug]
        title = VOLUME_NAMES.get(slug, slug.replace("-", " ").title())
        part_files = sorted((folder / "parts").glob("*.md"))
        records = [row for part in part_files for row in sections(part, title)]
        for record in records:
            entry_id = len(mcp_entries)
            path = record['href'].split('#')[0].removeprefix('source/').removesuffix('.html') + '.md'
            mcp_entries.append({
                'volume': slug, 'heading': record['heading'], 'path': path,
                'line': int(record['href'].split('#L')[1]), 'href': record['href'],
                'excerpt': record['text'][:2200],
                'shortened': len(record['text']) > 2200,
                'figures': record['figures'],
            })
            counts = Counter(re.findall(r'\w+', record['text'].casefold()))
            headings = Counter(re.findall(r'\w+', record['heading'].casefold()))
            for term in counts.keys() | headings.keys():
                score = min(counts[term], 12) + 8 * min(headings[term], 10)
                mcp_postings.setdefault(term, []).append([entry_id, score])
        for source_file in folder.rglob('*.md'):
            target = site / 'raw' / source_file.relative_to(MARKDOWN)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file, target)
        metadata = folder / 'source-metadata.json'
        if metadata.is_file():
            shutil.copyfile(metadata, site / 'raw' / slug / metadata.name)
        (data / f"{slug}.json").write_text(
            json.dumps(records, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )

        bundle_name = f"{slug}-markdown-{version_label}.zip"
        bundle_path = downloads / bundle_name
        with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
            archive.write(ROOT / "markdown" / "AGENTS.md", "AGENTS.md")
            archive.writestr("README-AI.md", bundle_readme.replace("{{SOURCE_PACKAGE_VERSION}}", version_label))
            for item in sorted(folder.rglob("*")):
                if item.is_file():
                    archive.write(item, (Path(slug) / item.relative_to(folder)).as_posix())
        volumes.append({"id": slug, "name": title, "index": f"data/{slug}.json", "download": f"downloads/{bundle_name}", "parts": len(part_files), "sourceVersion": version_label})

    (data / "volumes.json").write_text(
        json.dumps(volumes, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (data / "content-version.json").write_text(
        json.dumps(content_version, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (data / 'mcp-index.json').write_text(json.dumps({
        'version': content_version, 'entries': mcp_entries, 'postings': mcp_postings,
    }, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    write_reader_pages(site, repo_url, footer_template, volume_folders, content_version)
    print(f"Built {len(volumes)} volume indexes and bundles in {out}")


if __name__ == "__main__":
    main()
