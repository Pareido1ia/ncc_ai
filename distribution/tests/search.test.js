import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import worker from "../worker.js";
import { clauseRank, prepareSearch, rankBrowserResults } from "../site/search.js";

const site = new URL("../../dist/site/", import.meta.url);
const housing = "ncc-2025-abcb-housing-provisions";
const volumeOne = "ncc-2025-volume-one";
const volumeThree = "ncc-2025-volume-three";

async function volumeIndex(id) {
  return JSON.parse(await readFile(new URL(`data/${id}.json`, site), "utf8"));
}

test("clause rank compares complete IDs and accounts for jurisdiction", () => {
  const { clause } = prepareSearch("Clause 10.4.1(1)(a)");
  assert.equal(clause.id, "10.4.1");
  assert.ok(clauseRank("10.4.1 Required facilities", clause) > 0);
  assert.equal(clauseRank("10.4.10 A different clause", clause), 0);
  assert.equal(clauseRank("Table 10.4.1 A table", clause), 0);
  const state = prepareSearch("NSW C2D4").clause;
  assert.ok(clauseRank("NSW C2D4 State variation", state) > clauseRank("C2D4 National", state));
  assert.equal(clauseRank("QLD C2D4 Different state", state), 0);
});

test("website search ranks the requested clause first and preserves topic search", async () => {
  const records = await volumeIndex(housing);
  const [result] = rankBrowserResults(records, prepareSearch("10.4.1"));
  assert.equal(result.record.heading, "10.4.1 Required facilities");
  const [topic] = rankBrowserResults(records, prepareSearch("stair risers"));
  assert.ok(topic.record.heading.startsWith("11.2.2 "));

  const duplicates = (await Promise.all([volumeIndex(volumeOne), volumeIndex(volumeThree)])).flat();
  const results = rankBrowserResults(duplicates, prepareSearch("C2D4"), 2);
  assert.deepEqual(
    results.map(({ record }) => record.heading).sort(),
    ["C2D4 Buildings of multiple classification", "C2D4 General requirements"],
  );
});

test("MCP lists volume versions without loading the search index and retrieves exact clauses", async () => {
  const assetsRead = [];
  const env = { ASSETS: {
    async fetch(request) {
      const path = new URL(request.url).pathname.slice(1);
      assetsRead.push(path);
      return new Response(await readFile(new URL(path, site)));
    },
  } };
  const client = new Client({ name: "ncc-regression-test", version: "1" });
  const transport = new StreamableHTTPClientTransport(new URL("https://test.example/mcp"), {
    fetch: (input, init) => worker.fetch(new Request(input, init), env),
  });
  async function call(name, args = {}) {
    const response = await client.callTool({ name, arguments: args });
    assert.ok(!response.isError, JSON.stringify(response.content));
    const payload = JSON.parse(response.content[0].text);
    assert.equal(payload.service.version, client.getServerVersion().version);
    return payload;
  }

  try {
    await client.connect(transport);
    const { version, volumes } = await call("list_ncc_volumes");
    assert.deepEqual(assetsRead.sort(), ["data/content-version.json", "data/volumes.json"]);
    assert.equal(volumes.length, 5);
    for (const volume of volumes) {
      assert.equal(volume.sourceVersion, version.source_package_versions[volume.id]);
    }

    const { results: [clause] } = await call("search_ncc", { query: "10.4.1", volume: housing });
    assert.equal(clause.heading, "10.4.1 Required facilities");
    assert.equal(clause.sourceVersion, version.source_package_versions[housing]);
    const passage = await call("read_ncc_file", { path: clause.path, start_line: clause.line });
    assert.ok(passage.text.startsWith(`${clause.line}: ## 10.4.1 Required facilities`));

    const { results: duplicates } = await call("search_ncc", { query: "C2D4", max_results: 2 });
    assert.deepEqual(duplicates.map(({ volume }) => volume).sort(), [volumeOne, volumeThree]);
    const { results: scoped } = await call("search_ncc", {
      query: "C2D4(1)", volume: volumeThree, max_results: 1,
    });
    assert.equal(scoped[0].heading, "C2D4 General requirements");

    // Object prototype keys must behave like ordinary search terms.
    assert.ok(Array.isArray((await call("search_ncc", { query: "constructor" })).results));
  } finally {
    await client.close();
  }
});

test("MCP release notices reach existing tools and match the published site and tool list", async () => {
  const release = JSON.parse(await readFile(new URL("../mcp-release.json", import.meta.url), "utf8"));
  const published = JSON.parse(await readFile(new URL("data/mcp-release.json", site), "utf8"));
  assert.deepEqual(published, release);
  const homepage = await readFile(new URL("index.html", site), "utf8");
  assert.ok(homepage.includes('id="mcp-updates-heading"'));
  assert.ok(homepage.includes('id="mcp-refresh-heading"'));
  assert.ok(homepage.includes(`MCP release <strong>${release.version}</strong>`));
  assert.ok(!homepage.includes("{{MCP_RELEASE}}"));

  const env = { ASSETS: {
    async fetch(request) {
      const path = new URL(request.url).pathname.slice(1);
      return new Response(await readFile(new URL(path, site)));
    },
  } };
  const client = new Client({ name: "cached-ncc-connection", version: "1.0.0" });
  const transport = new StreamableHTTPClientTransport(new URL("https://preview.example/mcp"), {
    fetch: (input, init) => worker.fetch(new Request(input, init), env),
  });
  try {
    await client.connect(transport);
    // The old tool name and inputs still work; no update-check tool is needed.
    const response = await client.callTool({ name: "list_ncc_volumes", arguments: {} });
    assert.ok(!response.isError);
    const { service, version, volumes } = JSON.parse(response.content[0].text);
    assert.equal(volumes.length, 5);
    assert.equal(version.edition, "NCC 2025");
    assert.equal(client.getServerVersion().version, release.version);
    assert.deepEqual(service, { ...release, updates_url: "https://preview.example/#mcp-updates-heading" });
    const { tools } = await client.listTools();
    assert.deepEqual([...service.tools].sort(), tools.map(({ name }) => name).sort());

    const invalid = await client.callTool({ name: "read_ncc_file", arguments: { path: "../AGENTS.md" } });
    assert.equal(invalid.isError, true);
    assert.deepEqual(JSON.parse(invalid.content[0].text).service, service);

    const title = "Conversion issue & source context";
    const body = "Observed behaviour\nExpected behaviour\nSource: clause #1";
    const draft = await client.callTool({ name: "draft_github_issue", arguments: { title, body } });
    assert.ok(!draft.isError);
    const payload = JSON.parse(draft.content[0].text);
    assert.deepEqual(payload.service, service);
    assert.equal(payload.submitted, false);
    assert.equal(new URL(payload.url).searchParams.get("title"), title);
    assert.equal(new URL(payload.url).searchParams.get("body"), body);
  } finally {
    await client.close();
  }
});

test("project instructions share the MCP workflow and make source exclusivity an opt-in", async () => {
  const guidance = JSON.parse(await readFile(new URL("../assistant-guidance.json", import.meta.url), "utf8"));
  const project = await readFile(new URL("data/ncc-ai-project-instructions.txt", site), "utf8");
  const client = new Client({ name: "instructions-check", version: "1" });
  const transport = new StreamableHTTPClientTransport(new URL("https://test.example/mcp"), {
    fetch: (input, init) => worker.fetch(new Request(input, init), {}),
  });
  try {
    await client.connect(transport);
    const instructions = client.getInstructions();
    assert.ok(project.startsWith(guidance.setup));
    assert.ok(!instructions.includes(guidance.setup));
    for (const requirement of [guidance.introduction, guidance.scope, ...guidance.research_workflow, ...guidance.answer_requirements]) {
      assert.ok(instructions.includes(requirement));
      assert.ok(project.includes(requirement));
    }
    for (const restriction of guidance.source_restriction) {
      assert.ok(project.includes(restriction));
      assert.ok(!instructions.includes(restriction));
    }
    const { tools } = await client.listTools();
    for (const { name, description } of tools) {
      assert.equal(description, guidance.tools[name]);
      assert.ok(project.includes(description));
    }
  } finally {
    await client.close();
  }
});

test("source failures return actionable tool errors without implying an NCC answer", async () => {
  for (const failure of ["network", "http", "invalid-json"]) {
    const env = { ASSETS: {
      async fetch() {
        if (failure === "network") throw new Error("Simulated source outage");
        return new Response("Source unavailable", { status: failure === "http" ? 503 : 200 });
      },
    } };
    const client = new Client({ name: "source-failure-check", version: "1" });
    const transport = new StreamableHTTPClientTransport(new URL("https://test.example/mcp"), {
      fetch: (input, init) => worker.fetch(new Request(input, init), env),
    });
    try {
      await client.connect(transport);
      const response = await client.callTool({ name: "list_ncc_volumes", arguments: {} });
      assert.equal(response.isError, true, failure);
      const payload = JSON.parse(response.content[0].text);
      assert.match(payload.error, /could not be loaded/);
      assert.match(payload.guidance, /reconnect NCC AI or provide the relevant NCC text/);
      assert.ok(!Object.hasOwn(payload, "volumes"));
      assert.equal(payload.service.version, client.getServerVersion().version);
      if (failure !== "invalid-json") {
        const read = await client.callTool({ name: "read_ncc_file", arguments: { path: `${housing}/index.md` } });
        assert.equal(read.isError, true);
        const unread = JSON.parse(read.content[0].text);
        assert.match(unread.error, /could not be loaded/);
        assert.match(unread.guidance, /reconnect NCC AI or provide the relevant NCC text/);
        assert.ok(!Object.hasOwn(unread, "text"));
      }
    } finally {
      await client.close();
    }
  }
});

test("pagination returns the full source and empty searches do not claim no requirement exists", async () => {
  const records = await volumeIndex(housing);
  const record = records.find(({ heading }) => heading === "10.4.1 Required facilities");
  const path = `${housing}/parts/${record.file}`;
  const source = (await readFile(new URL(`raw/${path}`, site), "utf8")).replace(/^\uFEFF/, "").split(/\r?\n/);
  const env = { ASSETS: {
    async fetch(request) {
      return new Response(await readFile(new URL(new URL(request.url).pathname.slice(1), site)));
    },
  } };
  const client = new Client({ name: "source-context-check", version: "1" });
  const transport = new StreamableHTTPClientTransport(new URL("https://test.example/mcp"), {
    fetch: (input, init) => worker.fetch(new Request(input, init), env),
  });
  try {
    await client.connect(transport);
    const pages = [];
    let next = 1;
    while (next !== null) {
      const response = await client.callTool({ name: "read_ncc_file", arguments: { path, start_line: next, max_lines: 37 } });
      assert.ok(!response.isError);
      const page = JSON.parse(response.content[0].text);
      assert.equal(page.total_lines, source.length);
      assert.match(page.guidance, /Follow next_line/);
      assert.ok(page.next_line === null || page.next_line > next);
      pages.push(page.text);
      next = page.next_line;
    }
    assert.ok(pages.length > 1);
    assert.equal(pages.join("\n"), source.map((line, index) => `${index + 1}: ${line}`).join("\n"));

    const invalid = await client.callTool({ name: "read_ncc_file", arguments: { path, start_line: source.length + 1 } });
    assert.equal(invalid.isError, true);
    const empty = await client.callTool({ name: "search_ncc", arguments: { query: "zzznccnomatchzzzz" } });
    assert.ok(!empty.isError);
    const payload = JSON.parse(empty.content[0].text);
    assert.deepEqual(payload.results, []);
    assert.match(payload.guidance, /No matches do not prove that no requirement exists/);
  } finally {
    await client.close();
  }
});

test("figure links survive shortened excerpts and resolve to the image and its source page", async () => {
  const env = { ASSETS: {
    async fetch(request) {
      return new Response(await readFile(new URL(new URL(request.url).pathname.slice(1), site)));
    },
  } };
  const client = new Client({ name: "figure-links-check", version: "1" });
  const transport = new StreamableHTTPClientTransport(new URL("https://preview.example/mcp"), {
    fetch: (input, init) => worker.fetch(new Request(input, init), env),
  });
  async function call(name, args) {
    const response = await client.callTool({ name, arguments: args });
    assert.ok(!response.isError);
    return JSON.parse(response.content[0].text);
  }
  try {
    await client.connect(transport);
    const { results: [hit], guidance } = await call("search_ncc", { query: "11.2.2", volume: housing, max_results: 1 });
    assert.ok(hit.shortened);
    const figure = hit.figures.find(({ url }) => url.endsWith("image-11-2-2f-riser-and-going-dimensions-measurement.svg"));
    assert.ok(figure);
    assert.ok(!hit.excerpt.includes("image-11-2-2f-riser-and-going-dimensions-measurement.svg"));
    assert.equal(new URL(figure.url).origin, "https://preview.example");
    assert.equal(new URL(figure.reader_url).hash, `#L${figure.line}`);
    assert.match(guidance, /clickable links even if images cannot be displayed/);

    const page = await call("read_ncc_file", { path: hit.path, start_line: figure.line, max_lines: 1 });
    assert.deepEqual(page.figures, [figure]);
    assert.ok(page.text.includes("../images/image-11-2-2f-riser-and-going-dimensions-measurement.svg"));
    const preceding = await call("read_ncc_file", { path: hit.path, start_line: figure.line - 1, max_lines: 1 });
    assert.deepEqual(preceding.figures, []);

    const svg = await (await worker.fetch(new Request(figure.url), env)).text();
    assert.match(svg, /<svg\b/);
    const reader = await (await worker.fetch(new Request(figure.reader_url), env)).text();
    const anchor = reader.match(new RegExp(`<a id="L${figure.line}"[^>]+href="([^"]+)"`));
    assert.ok(anchor);
    assert.equal(new URL(anchor[1], figure.reader_url).href, figure.url);
    // Lazy SVGs need space reserved before loading, including on narrow screens.
    const image = reader.match(new RegExp(`<a id="L${figure.line}"[^>]*>\\s*<img([^>]+)>`));
    assert.ok(image);
    const width = Number(image[1].match(/\bwidth="(\d+)"/)[1]);
    const height = Number(image[1].match(/\bheight="(\d+)"/)[1]);
    const [, , svgWidth, svgHeight] = svg.match(/\bviewBox="([^"]+)"/)[1].trim().split(/[\s,]+/).map(Number);
    assert.ok(width > 100 && height > 20);
    assert.ok(Math.abs(width / height - svgWidth / svgHeight) < 0.02);
    assert.match(page.guidance, /do not infer its contents from the caption or claim to have viewed it/);
  } finally {
    await client.close();
  }
});

test("search and source reads omit unsupported applicability labels while raw metadata remains separate", async () => {
  const env = { ASSETS: {
    async fetch(request) {
      return new Response(await readFile(new URL(new URL(request.url).pathname.slice(1), site)));
    },
  } };
  const client = new Client({ name: "applicability-regression-check", version: "1" });
  const transport = new StreamableHTTPClientTransport(new URL("https://test.example/mcp"), {
    fetch: (input, init) => worker.fetch(new Request(input, init), env),
  });
  try {
    await client.connect(transport);
    const search = await client.callTool({ name: "search_ncc", arguments: { query: "A7G1", volume: volumeOne, max_results: 1 } });
    assert.ok(!search.isError);
    const { results: [hit] } = JSON.parse(search.content[0].text);
    assert.equal(hit.heading, "A7G1 United buildings");
    assert.ok(!hit.excerpt.includes("XML building applicability:"));
    const read = await client.callTool({ name: "read_ncc_file", arguments: { path: hit.path } });
    assert.ok(!read.isError);
    const page = JSON.parse(read.content[0].text);
    assert.match(page.text, /A7G1 only applies to Class 2 to 9 buildings/);
    assert.ok(!page.text.includes("XML building applicability:"));
    assert.ok(!page.text.includes("XML climate applicability:"));
    assert.match(page.guidance, /not XML building\/climate labels/);
    const metadata = JSON.parse(await readFile(new URL(`raw/${volumeOne}/source-metadata.json`, site), "utf8"));
    const raw = metadata.records.find(({ element, reference }) => element === "clause" && reference === "A7G1");
    assert.equal(raw.attributes.building, "Class 1a,Class 1b,Class 10a,Class 10b,Class 10c");
    assert.ok(!Object.hasOwn(raw, "applicability"));

    // Issue #5: the same unsupported label appeared throughout Specification 21.
    const specSearch = await client.callTool({ name: "search_ncc", arguments: { query: "S21C2", volume: volumeOne, max_results: 1 } });
    assert.ok(!specSearch.isError);
    const { results: [spec] } = JSON.parse(specSearch.content[0].text);
    assert.equal(spec.heading, "S21C2 Smoke exhaust capacity");
    assert.ok(!spec.excerpt.includes("XML building applicability:"));
    const specRead = await client.callTool({ name: "read_ncc_file", arguments: { path: spec.path, max_lines: 200 } });
    assert.ok(!specRead.isError);
    const specPage = JSON.parse(specRead.content[0].text);
    assert.match(specPage.text, /S21C1 Scope/);
    assert.match(specPage.text, /S21C2 Smoke exhaust capacity/);
    assert.ok(!specPage.text.includes("XML building applicability:"));
    assert.ok(specPage.figures.some(({ url }) => url.endsWith("image-S21C2-smoke-exhaust-rate.svg")));
    for (const reference of ["S21C1", "S21C2", "S21C3", "S21C4"]) {
      const record = metadata.records.find((entry) => entry.element === "clause" && entry.reference === reference);
      assert.equal(record.attributes.building, "Class 1a,Class 1b,Class 10a,Class 10b,Class 10c");
    }
  } finally {
    await client.close();
  }
});
