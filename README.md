# NCC AI

NCC AI makes the Australian National Construction Code (NCC) easier to search, read, and use with an AI assistant. The project converts the Australian Building Codes Board’s NCC 2025 XML releases to Markdown. It includes Volumes One, Two and Three, the ABCB Housing Provisions, and the Livable Housing Design Standard. [Source versions by volume](distribution/content-version.json)

## Use NCC AI

- **Browse** the [search site](https://ncc-ai.rl-site.workers.dev/) by topic, phrase, or clause number. Open a result to read the clause in context.
- **Connect an AI assistant** using the [setup guide](https://ncc-ai.rl-site.workers.dev/#mcp-heading). Add `https://ncc-ai.rl-site.workers.dev/mcp` as a remote **Streamable HTTP** server named **NCC AI**, with **no authentication**. Your assistant can list volumes, search passages, and read the converted source through the connection.
- **Use the files directly.** [Download a volume](https://ncc-ai.rl-site.workers.dev/#downloads-heading), unzip it, and upload the relevant Markdown files and `AGENTS.md` to your assistant. If your assistant can read a local checkout, start with [the Markdown reading guide](markdown/AGENTS.md).

For an NCC question, include the jurisdiction, building class if known, and relevant project date. Ask the assistant to cite the volume and specific clause, check definitions and variations, and follow cross-references. Verify consequential answers against the [published NCC](https://ncc.abcb.gov.au/). These files are a conversion and may contain gaps.

For a project that should use NCC AI exclusively for NCC requirements, copy the [optional project instructions](https://ncc-ai.rl-site.workers.dev/#project-instructions-heading) into your assistant's project or chat instructions. Your AI app controls whether it follows that source restriction.

## What’s in the repo

| Path | Purpose |
| --- | --- |
| [`markdown/`](markdown/) | Converted text, figures, and contents pages for each volume |
| [`ncc_to_md.py`](ncc_to_md.py) | Converts the ABCB’s XML archives to Markdown |
| [`distribution/build.py`](distribution/build.py) | Builds the search site, reader pages, indexes, and download ZIPs from the Markdown |
| [`distribution/site/`](distribution/site/) | Website source files and setup screenshots |
| [`distribution/worker.js`](distribution/worker.js) | Hosted MCP endpoint on Cloudflare Workers |
| [`distribution/mcp-release.json`](distribution/mcp-release.json) | MCP release details and connection refresh guidance |
| [`distribution/assistant-guidance.json`](distribution/assistant-guidance.json) | Shared assistant workflow and optional project instructions |
| [`distribution/content-version.json`](distribution/content-version.json) | XML source release for each volume |

## Run it locally

With Python installed, run from the repository root:

```sh
python -m pip install -r requirements-build.txt
python distribution/serve.py
```

Open [localhost:8000](http://127.0.0.1:8000/). To preview the built website and MCP together, install the Node dependencies with `npm ci`, then run `npm run dev`. Wrangler prints the local address, and the MCP endpoint is at `/mcp`.

The Cloudflare Worker builds and serves both from the same repo. The build command is `npm ci && python -m pip install -r requirements-build.txt && python distribution/build.py`. The deploy command is `npx wrangler deploy`.

When the ABCB publishes an update, run `python ncc_to_md.py <source-zip>` with the updated archive, review the generated diff and any conversion warnings, and update the source version for the volume you regenerated. See the [source update walkthrough](DISTRIBUTION.md#updating-the-ncc-files).

## Attribution and feedback

The National Construction Code 2025 was provided by the Australian Building Codes Board under the [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) licence. The source notice excludes third-party material, trade marks, images, and photographs. See [LICENSE.md](LICENSE.md) for the project code licence and details about the source material.

[Open a GitHub issue](https://github.com/Pareido1ia/ncc_ai/issues) to report a conversion problem or suggest an improvement. For a conversion issue, include the volume, clause or figure, and a link to the source if you have one.
