# Sharing the NCC Markdown

The search site, Markdown downloads, and MCP endpoint are deployed together as
a Cloudflare Worker. They all use the Markdown in `markdown/`. The build
writes generated files to `dist/`.

## Build locally

From the repository root, install the site renderer and run the builder:

```powershell
python -m pip install -r requirements-build.txt
python distribution/build.py
```

To build and preview the site in one step, run:

```powershell
python distribution/serve.py
```

Then open <http://127.0.0.1:8000/>. Keep that terminal window open while you
use the preview; press Ctrl+C there to stop it. The `dist/site/downloads/`
folder contains a ZIP archive for each volume. To preview the site and MCP
together, build the files, run `npm ci`, then run `npm run dev`. Wrangler
prints the local address, with the MCP endpoint at `/mcp`.

To set the GitHub project links explicitly when building, use:

```powershell
python distribution/build.py --repo-url https://github.com/OWNER/REPOSITORY
```

## Deploy the site and MCP

In Cloudflare, open **Workers & Pages → ncc-ai → Settings → Build**. Connect
the GitHub repository and use these settings:

| Setting | Value |
| --- | --- |
| Production branch | `main` |
| Root directory | `/` |
| Build command | `npm ci && python -m pip install -r requirements-build.txt && python distribution/build.py` |
| Deploy command | `npx wrangler deploy` |

With automatic deployments enabled, pushing to the production branch rebuilds
and deploys the site and MCP. Preview builds can be enabled for other
branches. [`wrangler.jsonc`](wrangler.jsonc) points to the generated
`dist/site/` assets and routes `/mcp` to the Worker. Commit the site source,
configuration, and converted Markdown. Keep `dist/` and downloaded ABCB ZIPs
out of the deployment commit.

After a build, open the site and try `10.4.1` in ABCB Housing Provisions.
The first result should be **10.4.1 Required facilities**. With an MCP client,
connect to `https://ncc-ai.rl-site.workers.dev/mcp`, check that it advertises
**NCC AI**, then try `list_ncc_volumes` and the same clause lookup.
The local search and MCP checks are available through `npm test` after building
the site and installing Node dependencies.

## Updating the NCC files

When ABCB publishes a corrected or updated source ZIP, download the affected
volume ZIP and run the converter from the repository root. For example:

```powershell
python ncc_to_md.py .\ncc-2025-volume-one-v1.3.zip
```

Pass multiple updated ZIPs to the same command if needed. The converter
regenerates only the supplied volume folders. Review the Markdown changes and
any conversion warnings. In
[`distribution/content-version.json`](distribution/content-version.json),
update the matching entries under `source_package_versions`. For example, a
Volume One update changes only `ncc-2025-volume-one` unless other volumes were
also regenerated. Add the official dataset URL under `source_package_urls`
for the new version so readers can open the source release.

Run `python distribution/serve.py` to rebuild and preview the update. Check
the affected volume’s reader page and download listing. Each volume carries its
own source version in the ZIP name and guide, reader page, and MCP volume list.
The homepage indicates when versions vary by volume.

If preview builds are enabled, review the Cloudflare preview before merging
the update to `main`.

## MCP server

NCC AI offers four tools over Streamable HTTP without authentication.
`list_ncc_volumes` returns the available volumes and source versions.
`search_ncc` finds passages and reader links. `read_ncc_file` reads the source
Markdown with line numbers. `draft_github_issue` creates a prefilled GitHub
issue link for the user to review and submit; it does not submit an issue. The
connected AI writes the answer.

Search results include a `figures` list for the matching section, including
figures beyond a shortened excerpt. Source reads include figures only from
the lines returned on that page. Each figure has a caption, source line,
absolute image `url` and a `reader_url` pointing to the figure in context.
The Markdown source text and its line numbers are preserved.

The reader pages anchor figures at their source lines and let users click
them to open the SVG at full size. AI clients that cannot display figures
inline should still return labelled clickable links. Sharing a link does not
mean the assistant has inspected the image; if visual interpretation is
needed and unavailable, it should explain the limit and ask for the figure.

### MCP releases and connection refresh

[`distribution/mcp-release.json`](distribution/mcp-release.json) is the shared
record for the MCP release version, date, changes, tool names, and refresh
guidance. Update it when tools or their definitions change. Its version is
separate from the NCC XML source versions in `content-version.json`.

The Worker advertises this release version and includes the record in the
`service` field of tool results, including results from existing tools. This
lets an assistant using a cached tool list receive refresh guidance. The site
build displays the same record under **What's new in NCC AI**, and publishes
it at `/data/mcp-release.json`. Rebuild and deploy the site and Worker together
after changing the release record.

The server cannot inspect a client's cached tool list. Assistants should
suggest refreshing once per conversation if a listed tool is unavailable,
rather than claim that the connection has been detected as outdated. Keep
existing tool names and inputs working where possible so older connections
can still receive the notice.

For ChatGPT, open **Plugins**, select the NCC AI connection, choose **Refresh**,
and start a new conversation. Other clients have their own refresh or
reconnect controls. See the [ChatGPT refresh guidance](https://developers.openai.com/plugins/deploy/connect-chatgpt#refresh-metadata).

### Assistant and project instructions

[`distribution/assistant-guidance.json`](distribution/assistant-guidance.json)
holds the common research workflow, answer requirements, tool descriptions
and result guidance. The Worker uses it for MCP instructions and tool results.
The site builder uses the same content for the optional project instruction
under **Connect your AI with MCP → Optional project instructions**, including
a copy button and a text download at `/data/ncc-ai-project-instructions.txt`.

The project instruction adds an explicit NCC AI-only source restriction for
users who choose it. That restriction is not automatically imposed by the
MCP server; the host AI app controls which instructions it follows and which
tools it can use. A reminder for the user to verify consequential answers
against the published NCC does not authorize the assistant to browse outside
NCC AI under that restriction.

When changing this guidance, rebuild and deploy both the site and Worker,
update the MCP release record, and refresh the connection metadata. Tests can
check the instructions delivered and the tool behaviour, but cannot prove
that external AI clients will comply.

## Source and use notes

Raw XML `building` and `climate` attributes are retained in each volume's
`source-metadata.json`, including in downloads and at
`/raw/<volume-id>/source-metadata.json`. Their inclusion/exclusion semantics
are not defined by the supplied schemas, so the converter does not present
these values as applicability statements. Determine applicability from the
provisions and their qualifying material. Older conversions labelled these
attributes **XML building applicability** and **XML climate applicability**;
replace those downloads and refresh copied assistant instructions.

The ZIPs contain the relevant converted volume, figures, the conversion
warnings (when present), and the AI reading instructions. An assistant should
cite the volume and clause, inspect definitions and jurisdictional variations,
follow relevant cross-references, and check consequential answers against the
published NCC at <https://ncc.abcb.gov.au/>. The conversion is not authoritative
legal text.

The source publication states that NCC 2025 material was provided by the ABCB
under CC BY 4.0, excluding third-party material, trade marks, images, and
photographs. The site and bundle guide provide the required attribution; each
volume bundle also retains the complete source notice in its front matter.
