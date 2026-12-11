import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { WebStandardStreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js';
import { z } from 'zod';
import { clauseRank, prepareSearch } from './site/search.js';
import mcpRelease from './mcp-release.json' with { type: 'json' };
import assistantGuidance from './assistant-guidance.json' with { type: 'json' };

const instructions = [assistantGuidance.introduction, assistantGuidance.scope, ...assistantGuidance.research_workflow,
  ...assistantGuidance.answer_requirements].join('\n\n');
const annotations = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
let searchIndex;

function figureLink(caption, imageHref, line, readerHref, origin) {
  return { caption, line, url: new URL('/' + imageHref, origin).href,
    reader_url: new URL('/' + readerHref.split('#')[0] + `#L${line}`, origin).href };
}

function pageFigures(lines, path, startLine, origin) {
  const volume = path.split('/')[0];
  const readerHref = 'source/' + path.replace(/\.md$/, '.html');
  return lines.flatMap((line, offset) => [...line.matchAll(/!\[([^\]\r\n]*)\]\(\.\.\/images\/([a-zA-Z0-9_.-]+\.svg)\)/g)]
    .map((match) => figureLink(match[1], `source/${volume}/images/${match[2]}`, startLine + offset, readerHref, origin)));
}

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
  const withSourceErrors = (handler) => async (args) => {
    try {
      return await handler(args);
    } catch {
      return { ...result({ error: 'NCC AI source data could not be loaded.',
        guidance: assistantGuidance.result_guidance.unavailable }), isError: true };
    }
  };
  server.registerTool('list_ncc_volumes', {
    description: assistantGuidance.tools.list_ncc_volumes,
    inputSchema: {}, annotations,
  }, withSourceErrors(async () => {
    const [version, volumes] = await Promise.all([
      readJson('/data/content-version.json'),
      readJson('/data/volumes.json'),
    ]);
    return result({ version, volumes, guidance: assistantGuidance.result_guidance.volumes });
  }));
  server.registerTool('search_ncc', {
    description: assistantGuidance.tools.search_ncc,
    inputSchema: {
      query: z.string().trim().min(1).max(300),
      volume: z.string().max(100).optional(),
      max_results: z.number().int().min(1).max(15).default(8),
    }, annotations,
  }, withSourceErrors(async ({ query, volume, max_results }) => {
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
        figures: (entry.figures || []).map(({ caption, href, line }) => figureLink(caption, href, line, entry.href, origin)),
        sourceVersion: index.version.source_package_versions[entry.volume],
        url: new URL('/' + entry.href, origin).href,
      }));
    return result({ version: index.version, results: hits, guidance: assistantGuidance.result_guidance.search });
  }));
  server.registerTool('read_ncc_file', {
    description: assistantGuidance.tools.read_ncc_file,
    inputSchema: {
      path: z.string().max(300),
      start_line: z.number().int().min(1).default(1),
      max_lines: z.number().int().min(1).max(200).default(100),
    }, annotations,
  }, withSourceErrors(async ({ path, start_line, max_lines }) => {
    if (!/^ncc-2025-[a-z-]+\/(?:parts\/)?[a-zA-Z0-9_.-]+\.md$/.test(path) || path.includes('..')) {
      return { ...result({ error: 'Use a relative NCC Markdown path returned by search or a volume index.md.' }), isError: true };
    }
    const response = await env.ASSETS.fetch(new Request(new URL('/raw/' + path, origin)));
    if (!response.ok) {
      if (response.status !== 404) throw new Error('Source data unavailable.');
      return { ...result({ error: 'Markdown file not found. Check the path returned by search.',
        guidance: assistantGuidance.result_guidance.unavailable }), isError: true };
    }
    const lines = (await response.text()).replace(/^\uFEFF/, '').split(/\r?\n/);
    if (start_line > lines.length) return { ...result({ error: 'start_line exceeds total_lines.', total_lines: lines.length }), isError: true };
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
      figures: pageFigures(lines.slice(start_line - 1, end), path, start_line, origin),
      text: output.join('\n'), guidance: assistantGuidance.result_guidance.read });
  }));
  server.registerTool('draft_github_issue', {
    description: assistantGuidance.tools.draft_github_issue,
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
      'Access-Control-Allow-Methods': 'POST, DELETE, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Accept, MCP-Protocol-Version, MCP-Session-Id, Last-Event-ID',
      'Access-Control-Expose-Headers': 'MCP-Session-Id, MCP-Protocol-Version',
    };
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (request.method === 'GET') {
      return new Response(null, { status: 405, headers: { ...cors, Allow: 'POST, DELETE, OPTIONS' } });
    }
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
