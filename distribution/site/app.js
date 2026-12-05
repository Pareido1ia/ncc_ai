const form = document.querySelector("#search-form");
const queryInput = document.querySelector("#query");
const volumeSelect = document.querySelector("#volume");
const statusEl = document.querySelector("#status");
const resultsEl = document.querySelector("#results");
const downloadList = document.querySelector("#download-list");
const siteBase = new URL("./", document.baseURI);
const volumesUrl = new URL("data/volumes.json", siteBase);
const cache = new Map();
const mcpUrl = document.querySelector("#mcp-url");
const copyMcpUrl = document.querySelector("#copy-mcp-url");
const copyStatus = document.querySelector("#mcp-copy-status");

// Local previews still show an address hosted online for remote AI clients.
if (window.location.protocol === "https:") {
  mcpUrl.textContent = new URL("/mcp", window.location.origin).href;
}

if (navigator.clipboard?.writeText) {
  copyMcpUrl.hidden = false;
  copyMcpUrl.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(mcpUrl.textContent);
      copyStatus.textContent = "MCP URL copied.";
    } catch {
      copyStatus.textContent = "Select and copy the URL manually.";
    }
  });
}

function openLinkedPanel() {
  const heading = document.getElementById(window.location.hash.slice(1));
  const panels = "details.info-panel, details.setup-option";
  let panel = heading?.closest(panels);
  let opened = false;
  while (panel) {
    if (!panel.open) {
      panel.open = true;
      opened = true;
    }
    panel = panel.parentElement.closest(panels);
  }
  if (opened) requestAnimationFrame(() => heading.scrollIntoView({ block: "start" }));
}

openLinkedPanel();
window.addEventListener("hashchange", openLinkedPanel);
document.addEventListener("click", (event) => {
  const anchor = event.target.closest('a[href^="#"]');
  if (anchor && anchor.hash === window.location.hash) openLinkedPanel();
});

function text(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = value;
  return node;
}

function tokens(value) {
  return value.toLocaleLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
}

async function loadIndex(volume) {
  if (!cache.has(volume.id)) {
    cache.set(volume.id, fetch(new URL(volume.index, siteBase)).then((response) => {
      if (!response.ok) throw new Error(`Could not load ${volume.name} search data.`);
      return response.json();
    }));
  }
  return cache.get(volume.id);
}

function scoreRecord(record, terms, fullQuery) {
  const heading = record.heading.toLocaleLowerCase();
  const haystack = `${record.heading}\n${record.file}\n${record.text}`.toLocaleLowerCase();
  let score = heading.includes(fullQuery) ? 16 : 0;
  for (const term of terms) {
    const headingHits = heading.split(term).length - 1;
    const allHits = haystack.split(term).length - 1;
    score += headingHits * 8 + Math.min(allHits, 12);
  }
  return score;
}

function makeSnippet(value, terms) {
  const plain = value.replace(/[#*_`>|\[\]{}]/g, " ").replace(/\s+/g, " ").trim();
  const lower = plain.toLocaleLowerCase();
  const offsets = terms.map((term) => lower.indexOf(term)).filter((offset) => offset >= 0);
  const start = offsets.length ? Math.max(0, Math.min(...offsets) - 90) : 0;
  return `${start ? "…" : ""}${plain.slice(start, start + 260)}${plain.length > start + 260 ? "…" : ""}`;
}

function renderResults(rows, terms) {
  resultsEl.replaceChildren();
  for (const { record } of rows) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.className = "result-title";
    link.href = record.href;
    link.textContent = record.heading;
    item.append(link);
    item.append(text("span", "result-meta", `${record.volume} · ${record.file}`));
    item.append(text("p", "snippet", makeSnippet(record.text, terms)));
    resultsEl.append(item);
  }
}

async function search(event) {
  event?.preventDefault();
  const raw = queryInput.value.trim();
  const terms = [...new Set(tokens(raw))];
  const fullQuery = raw.toLocaleLowerCase();
  resultsEl.replaceChildren();
  if (!terms.length) {
    statusEl.textContent = "Enter a topic, phrase, or clause number to search.";
    return;
  }
  statusEl.textContent = "Searching the selected volumes…";
  try {
    const chosen = volumeSelect.value ? volumes.filter((v) => v.id === volumeSelect.value) : volumes;
    const indexes = await Promise.all(chosen.map(loadIndex));
    const rows = indexes.flat().map((record) => ({ record, score: scoreRecord(record, terms, fullQuery) }))
      .filter((row) => row.score > 0).sort((a, b) => b.score - a.score).slice(0, 30);
    statusEl.textContent = rows.length ? `${rows.length} results shown, ranked by matching words.` : "No matches found. Try a clause number, a shorter phrase, or another volume.";
    renderResults(rows, terms);
  } catch (error) {
    statusEl.textContent = error.message || "Search could not load the index.";
  }
}

let volumes = [];
fetch(volumesUrl).then((response) => {
  if (!response.ok) throw new Error("Could not load the volume list.");
  return response.json();
}).then((items) => {
  volumes = items;
  for (const volume of volumes) {
    const option = document.createElement("option");
    option.value = volume.id;
    option.textContent = volume.name;
    volumeSelect.append(option);
    const li = document.createElement("li");
    const link = document.createElement("a");
    link.href = new URL(volume.download, siteBase).href;
    link.textContent = `${volume.name} — source ${volume.sourceVersion} (${volume.parts} Markdown files)`;
    link.setAttribute("download", "");
    li.append(link);
    downloadList.append(li);
  }
  statusEl.textContent = "Choose a volume or search all volumes.";
}).catch((error) => {
  statusEl.textContent = error.message;
});

form.addEventListener("submit", search);
volumeSelect.addEventListener("change", () => {
  if (queryInput.value.trim()) search();
});
