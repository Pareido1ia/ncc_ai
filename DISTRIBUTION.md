# Sharing the NCC Markdown

This repository can generate a static, keyboard-accessible search page and one
AI upload bundle per NCC volume. The generated files are written to `dist/` and
are not committed to the repository.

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
folder contains separate ZIP archives for each volume. To set the source links
explicitly when building, use:

```powershell
python distribution/build.py --repo-url https://github.com/OWNER/REPOSITORY
```

## Publish the site

The output under `dist/site/` is a static website and can be hosted on GitHub
Pages, Cloudflare Pages, or another static host. No API key or AI provider is
required to search or download the files. Deploy `dist/site/` as the site root.
For Cloudflare Pages Git builds, use `pip install -r requirements-build.txt &&
python distribution/build.py` as the build command and `dist/site` as the output
directory.

### Cloudflare Pages setup

1. Push this project to GitHub, including `distribution/`, `markdown/`,
   `ncc_to_md.py`, and `requirements-build.txt`. Do not add the local `dist/`
   build output or the original source ZIP files just for deployment.
2. In Cloudflare, open **Workers & Pages** and create a Pages project by
   importing the existing GitHub repository.
3. Choose `main` as the production branch. Leave the root directory as `/`.
4. Set the build command to
   `python -m pip install -r requirements-build.txt && python distribution/build.py`.
5. Set the build output directory to `dist/site`, then deploy.

Cloudflare deploys pushes to `main` as the live site and gives other branches
preview URLs. Use a branch preview to review an NCC update before merging it to
`main`.

## Updating the NCC files

When ABCB publishes a corrected or updated source ZIP, download the affected
volume ZIP and run the converter from the repository root. For example:

```powershell
python ncc_to_md.py .\ncc-2025-volume-one-v1.3.zip
```

Pass multiple updated ZIPs to the same command if needed. The converter
regenerates only the supplied volume folders. Review the Markdown changes and
any conversion warnings, then update `source_package_version` in
`distribution/content-version.json` to match the source ZIP release. Run
`python distribution/serve.py` to rebuild the site and preview the updated
content locally. The source version appears on the site, rendered pages,
download bundles, and MCP server instructions.

For a safe publish, put the update on a branch, push it to GitHub, and review
the Cloudflare preview URL. If it looks right, merge the branch to `main`;
Cloudflare then rebuilds and publishes the live site. Keep the downloaded ZIP
outside Git unless you specifically want to archive those source files in the
repository.

## MCP server

The repository also includes a read-only MCP server. From a local checkout,
install `requirements.txt` and run `python ncc_mcp.py`. The Streamable HTTP MCP
endpoint is served at `http://localhost:8000/mcp`. It exposes `search_ncc`,
`read_ncc_file`, and `list_ncc_volumes`.

To create a public endpoint without managing a server, connect this repository
to Render and deploy the included `render.yaml` using its Free web service.
Render's free service sleeps after 15 minutes without traffic, so the first
request after an idle period may take about a minute to wake it. Once deployed,
use the service's HTTPS address with `/mcp` as the MCP endpoint in a compatible
AI client's custom connector settings. Claude remote connectors can use it;
ChatGPT access depends on the account plan and workspace controls. Check each
provider's current MCP support before sharing setup instructions.

The server is read-only and returns source paths with passages. It does not
generate answers itself; the connected AI searches and explains those passages.

## Source and use notes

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
