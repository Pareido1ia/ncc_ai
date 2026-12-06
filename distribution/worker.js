import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { WebStandardStreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js';
import { z } from 'zod';
import { clauseRank, prepareSearch } from './site/search.js';
import mcpRelease from './mcp-release.json' with { type: 'json' };

const instructions = `Search and read the NCC 2025 Markdown conversion. Cite the volume and exact clause, subclause, table or figure for every requirement. Check the relevant volume's Glossary for defined terms. Ask which jurisdiction applies; account for state and territory variations and follow cross-references, including Housing Provisions. Distinguish mandatory requirements from Explanatory Information, notes, applications, limitations and exemptions. Read surrounding clauses and subsequent pages when needed. Figures are linked in Markdown: do not infer dimensions from captions alone. Flag conversion gaps and verify consequential answers against https://ncc.abcb.gov.au/. Use list_ncc_volumes to identify the source version. Search is keyword based: try concise terms, synonyms and clause IDs rather than a whole question. When the user asks to report a repository issue, use draft_github_issue to make a prefilled link for them to review and submit; it does not submit the issue.`;
const annotations = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
let searchIndex;

async function asset(env, origin, path) {
  const response = await env.ASSETS.fetch(new Request(new URL(path, origin)));
  if (!response.ok) throw new Error('Source data unavailable.');
  return response;
}

function createServer(env, origin) {
  const server = new McpServer({ name: 'NCC AI', version: mcpRelease.version }, {
    instructions: `${instructions} Tool results include service release details. ${mcpRelease.assistant_guidance}`,
  });
  // Existing tools carry the notice even when a client has an older tool list.
  const service = { ...mcpRelease, updates_url: new URL('/#mcp-updates-heading', origin).href };
  const result = (value) => ({ content: [{ type: 'text', text: JSON.stringify({ ...value, service }) }] });
  const readJson = async (path) => (await asset(env, origin, path)).json();
  server.registerTool('list_ncc_volumes', {
    description: 'List available NCC volumes, their IDs and the XML source version for each.',
    inputSchema: {}, annotations,
  }, async () => {
    const [version, volumes] = await Promise.all([
      readJson('/data/content-version.json'),
      readJson('/data/volumes.json'),
    ]);
    return result({ version, volumes });
  });
  server.registerTool('search_ncc', {
    description: 'Search NCC topics, phrases, clause IDs, tables and figures. Use short keywords and optional volume ID. Returns excerpts, source lines and reader URLs. Follow with read_ncc_file for context, Glossary definitions and variations.',
    inputSchema: {
      query: z.string().trim().min(1).max(300),
      volume: z.string().max(100).optional(),
      max_results: z.number().int().min(1).max(15).default(8),
    }, annotations,
  }, async ({ query, volume, max_results }) => {
    const { clause, terms } = prepareSearch(query);
    if (!searchIndex) searchIndex = await readJson('/data/mcp-index.json');
    const index = searchIndex;
    const scores = new Map();
    for (const term of terms) {
      if (!Object.hasOwn(index.postings, term)) continue;
      for (const [id, weight] of index.postings[term]) {
        if (volume && index.entries[id].volume !== volume) continue;
        const previous = scores.get(id) || { score: 0, matched: 0 };
        scores.set(id, { score: previous.score + weight, matched: previous.matched + 1 });
      }
    }
    const hits = [...scores].map(([id, score]) => {
      const entry = index.entries[id];
      return { entry, exact: clauseRank(entry.heading, clause), ...score };
    })
      .sort((a, b) => b.exact - a.exact || b.matched - a.matched || b.score - a.score)
      .slice(0, max_results)
      .map(({ entry }) => ({
        ...entry,
        sourceVersion: index.version.source_package_versions[entry.volume],
        url: new URL('/' + entry.href, origin).href,
      }));
    return result({ version: index.version, results: hits, guidance: 'Read full context with read_ncc_file. If no matches, try shorter terms or list_ncc_volumes for valid volume IDs.' });
  });
  server.registerTool('read_ncc_file', {
    description: 'Read Markdown by relative path returned from search, or a volume index.md. Paginate using next_line until the relevant clause, notes and variations are complete. Line numbers match the source file.',
    inputSchema: {
      path: z.string().max(300),
      start_line: z.number().int().min(1).default(1),
      max_lines: z.number().int().min(1).max(200).default(100),
    }, annotations,
  }, async ({ path, start_line, max_lines }) => {
    if (!/^ncc-2025-[a-z-]+\/(?:parts\/)?[a-zA-Z0-9_.-]+\.md$/.test(path) || path.includes('..')) {
      return { ...result({ error: 'Use a relative NCC Markdown path returned by search or a volume index.md.' }), isError: true };
    }
    const response = await env.ASSETS.fetch(new Request(new URL('/raw/' + path, origin)));
    if (!response.ok) return { ...result({ error: 'Markdown file not found.' }), isError: true };
    const lines = (await response.text()).replace(/^\uFEFF/, '').split(/\r?\n/);
    if (start_line > lines.length) return result({ error: 'start_line exceeds total_lines.', total_lines: lines.length });
    let end = start_line - 1;
    const output = [];
    let characters = 0;
    while (end < lines.length && output.length < max_lines) {
      const line = `${end + 1}: ${lines[end]}`;
      if (output.length && characters + line.length > 24000) break;
      output.push(line);
      characters += line.length;
      end++;
    }
    return result({ path, url: new URL('/source/' + path.replace(/\.md$/, '.html'), origin).href,
      start_line, end_line: end, total_lines: lines.length, next_line: end < lines.length ? end + 1 : null,
      text: output.join('\n') });
  });
  server.registerTool('draft_github_issue', {
    description: 'Create a prefilled GitHub issue link for the user to review and submit. This does not create or submit an issue. Use only when the user asks to report a problem or suggestion. Include relevant volume, clause or figure, source details, and reproduction steps when available.',
    inputSchema: {
      title: z.string().trim().min(1).max(200),
      body: z.string().trim().min(1).max(5000),
    }, annotations,
  }, async ({ title, body }) => {
    const issueUrl = new URL('https://github.com/Pareido1ia/ncc_ai/issues/new');
    issueUrl.searchParams.set('title', title);
    issueUrl.searchParams.set('body', body);
    return result({ url: issueUrl.href, submitted: false,
      note: 'Review the prefilled issue on GitHub and submit it there if it looks right.' });
  });
  return server;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== '/mcp' && url.pathname !== '/mcp/') return env.ASSETS.fetch(request);
    const cors = {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'POST, GET, DELETE, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Accept, MCP-Protocol-Version, MCP-Session-Id, Last-Event-ID',
      'Access-Control-Expose-Headers': 'MCP-Session-Id, MCP-Protocol-Version',
    };
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    const server = createServer(env, url.origin);
    await server.connect(transport);
    try {
      const response = await transport.handleRequest(request);
      const headers = new Headers(response.headers);
      for (const [key, value] of Object.entries(cors)) headers.set(key, value);
      return new Response(response.body, { status: response.status, headers });
    } finally {
      await server.close();
    }
  },
};
