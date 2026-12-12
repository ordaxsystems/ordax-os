import {
  FILE_SEARCH_SCHEMA,
  MAX_FILE_SEARCH_CONTENT_CHARS,
  MAX_FILE_SEARCH_INDEX_ENTRIES,
  MAX_FILE_SEARCH_TOTAL_CONTENT_CHARS,
  assertFileSearchPort,
  isIgnoredFileSearchPath,
  validateFileSearchIndexEntries,
  validateFileSearchLimit,
  validateFileSearchQuery,
  validateFileSearchResult,
  validateFileSearchSnapshot,
} from "../../contracts/file-search.mjs";
import {
  assertFileSearchStore,
  validateFileSearchStorePayload,
} from "../../contracts/file-search-store.mjs";
import {
  MAX_TEXT_FILE_BYTES,
  assertFileSpacePort,
  validateFileListing,
  validateTextFile,
} from "../../contracts/file-space.mjs";

// Bounded local search over the device-local file space: name + text
// content, accent/case-insensitive, no account and no cloud. The index is
// incremental (unchanged size+modifiedAt entries are never re-read),
// persisted only through the local store port, and fail-soft throughout:
// a broken folder, file or store degrades to a partial/session index
// instead of breaking search or the Files surface.
const TEXT_EXTENSIONS = new Set([
  "txt", "md", "markdown", "csv", "tsv", "json", "log", "xml", "html", "htm",
  "css", "js", "mjs", "cjs", "ts", "tsx", "jsx", "py", "rs", "go", "java",
  "c", "h", "cpp", "hpp", "cs", "rb", "php", "sh", "ps1", "bat", "yml",
  "yaml", "toml", "rst", "tex", "sql", "svg",
]);
const TEXT_NAMES = new Set(["readme", "license", "licence", "changelog", "makefile", "dockerfile"]);
const CREDENTIAL_LINE = /(password|passwd|secret|token|api[_-]?key|private[_-]?key|authorization)\s*[:=]/i;
const READ_CONCURRENCY = 4;

function fold(value) {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function isTextEntry(name) {
  const lower = name.toLowerCase();
  if (TEXT_NAMES.has(lower)) return true;
  const dot = lower.lastIndexOf(".");
  return dot > 0 && TEXT_EXTENSIONS.has(lower.slice(dot + 1));
}

// Content is indexed for the owner's own search, but credential-looking
// lines and key material never enter the index or a snippet.
function sanitizeContent(text, maxChars) {
  if (/-----BEGIN [A-Z ]*PRIVATE KEY-----/.test(text)) return "";
  const kept = text.split(/\r?\n/).filter((line) => !CREDENTIAL_LINE.test(line));
  return kept.join("\n").slice(0, maxChars);
}

function wrap(entry) {
  return {
    entry,
    foldedName: fold(entry.name),
    foldedPath: fold(entry.path),
    foldedText: entry.text ? fold(entry.text) : "",
  };
}

function boundedLimit(value, fallback, maximum) {
  if (value === undefined) return fallback;
  if (!Number.isInteger(value) || value < 1) {
    throw new TypeError("File-search limits must be positive integers");
  }
  return Math.min(value, maximum);
}

export function createFileSearchRuntime({
  fileSpace,
  store = null,
  now = Date.now,
  maxEntries,
  maxDepth = 12,
  maxScanned = 10000,
  contentChars,
  totalContentChars,
  staleAfterMs = 60000,
} = {}) {
  const files = assertFileSpacePort(fileSpace);
  if (typeof now !== "function") {
    throw new TypeError("File-search runtime requires a clock function");
  }
  const entryCap = boundedLimit(maxEntries, MAX_FILE_SEARCH_INDEX_ENTRIES, MAX_FILE_SEARCH_INDEX_ENTRIES);
  const depthCap = boundedLimit(maxDepth, 12, 32);
  const scannedCap = boundedLimit(maxScanned, 10000, 100000);
  const perFileChars = boundedLimit(contentChars, MAX_FILE_SEARCH_CONTENT_CHARS, MAX_FILE_SEARCH_CONTENT_CHARS);
  const totalChars = boundedLimit(
    totalContentChars, MAX_FILE_SEARCH_TOTAL_CONTENT_CHARS, MAX_FILE_SEARCH_TOTAL_CONTENT_CHARS,
  );
  if (!Number.isInteger(staleAfterMs) || staleAfterMs < 0) {
    throw new TypeError("File-search staleAfterMs must be a non-negative integer");
  }
  const durableStore = store === null ? null : assertFileSearchStore(store);
  let persistence = durableStore?.scope ?? "session";
  let index = new Map();
  let state = "idle";
  let skippedEntries = 0;
  let truncated = false;
  let updatedAt = null;
  let inFlight = null;
  const listeners = new Set();

  if (durableStore) {
    try {
      for (const entry of validateFileSearchStorePayload(durableStore.load())) {
        index.set(entry.path, wrap(entry));
      }
      if (index.size > 0) state = "ready";
    } catch {
      index = new Map();
      persistence = "session";
    }
  }

  const getSnapshot = () => validateFileSearchSnapshot({
    persistence, state, indexedEntries: index.size, skippedEntries, truncated, updatedAt,
  });
  const emit = () => {
    const snapshot = getSnapshot();
    for (const listener of [...listeners]) {
      try { listener(snapshot); } catch { /* a listener never breaks indexing */ }
    }
  };
  const persist = () => {
    if (!durableStore) { persistence = "session"; return; }
    try {
      const entries = validateFileSearchIndexEntries(
        [...index.values()].map((wrapped) => wrapped.entry),
      );
      persistence = durableStore.save(entries) !== false && durableStore.scope === "device"
        ? "device" : "session";
    } catch {
      persistence = "session";
    }
  };

  async function runRefresh() {
    state = "indexing";
    emit();
    const previous = index;
    const next = new Map();
    const listedDirs = new Set();
    const pendingReads = [];
    let scanned = 0;
    let skipped = 0;
    let cut = false;
    let contentBudget = totalChars;
    const queue = [{ path: "/", depth: 0 }];

    const accept = (entry) => {
      if (next.size >= entryCap) { cut = true; return false; }
      let text = entry.text ?? "";
      if (text.length > contentBudget) text = "";
      contentBudget -= text.length;
      next.set(entry.path, wrap({ ...entry, text }));
      return true;
    };

    while (queue.length > 0) {
      const { path, depth } = queue.shift();
      let listing;
      try {
        listing = validateFileListing(await files.list(path));
        if (listing.path !== path) throw new TypeError("listing path mismatch");
      } catch {
        skipped += 1;
        continue;
      }
      listedDirs.add(path);
      for (const child of listing.entries) {
        scanned += 1;
        if (scanned > scannedCap) { cut = true; break; }
        const childPath = path === "/" ? `/${child.name}` : `${path}/${child.name}`;
        if (isIgnoredFileSearchPath(childPath)) { skipped += 1; continue; }
        const prior = previous.get(childPath)?.entry;
        const unchanged = prior && prior.kind === child.kind
          && prior.size === child.size && prior.modifiedAt === child.modifiedAt;
        if (child.kind === "directory") {
          if (!accept({ path: childPath, ...child, text: "" })) continue;
          if (depth < depthCap) queue.push({ path: childPath, depth: depth + 1 });
          else cut = true;
        } else if (unchanged) {
          accept(prior);
        } else if (child.size > 0 && child.size <= MAX_TEXT_FILE_BYTES && isTextEntry(child.name)) {
          // Reserve the index slot now (name-searchable even if the read
          // fails); content fills in after the bounded reads below.
          if (accept({ path: childPath, ...child, text: "" })) {
            pendingReads.push({ path: childPath, ...child });
          }
        } else {
          accept({ path: childPath, ...child, text: "" });
        }
      }
      if (cut && next.size >= entryCap) break;
    }

    // Bounded-concurrency content reads for new/changed text files only;
    // a failed read still indexes the file by name.
    for (let offset = 0; offset < pendingReads.length; offset += READ_CONCURRENCY) {
      const chunk = pendingReads.slice(offset, offset + READ_CONCURRENCY);
      const texts = await Promise.all(chunk.map(async (candidate) => {
        try {
          const file = validateTextFile(await files.readTextFile(candidate.path));
          if (file.path !== candidate.path) return "";
          return sanitizeContent(file.text, perFileChars);
        } catch {
          skipped += 1;
          return "";
        }
      }));
      chunk.forEach((candidate, position) => {
        let text = texts[position];
        if (!text || !next.has(candidate.path)) return;
        if (text.length > contentBudget) text = "";
        contentBudget -= text.length;
        next.set(candidate.path, wrap({ ...candidate, text }));
      });
    }

    if (listedDirs.size === 0) {
      // Root unreachable: keep serving the previous index, never wipe it.
      state = previous.size > 0 ? "partial" : "idle";
      skippedEntries = skipped;
      truncated = cut;
      emit();
      return getSnapshot();
    }
    // Prune deletions only under directories that were fully listed;
    // unseen entries elsewhere (error/depth/truncation) survive as stale.
    for (const wrapped of previous.values()) {
      const { path } = wrapped.entry;
      if (next.has(path) || isIgnoredFileSearchPath(path)) continue;
      const parent = path.slice(0, path.lastIndexOf("/")) || "/";
      if (!listedDirs.has(parent) && next.size < entryCap) accept(wrapped.entry);
    }

    index = next;
    skippedEntries = skipped;
    truncated = cut;
    state = cut || skipped > 0 ? "partial" : "ready";
    updatedAt = now();
    persist();
    emit();
    return getSnapshot();
  }

  const refresh = () => {
    if (!inFlight) {
      inFlight = runRefresh()
        .catch(() => getSnapshot())
        .finally(() => { inFlight = null; });
    }
    return inFlight;
  };

  function snippetFor(wrapped, tokens) {
    if (!wrapped.entry.text) return null;
    let at = -1;
    for (const token of tokens) {
      const found = wrapped.foldedText.indexOf(token);
      if (found >= 0 && (at < 0 || found < at)) at = found;
    }
    if (at < 0) return null;
    const start = Math.max(0, at - 70);
    const raw = wrapped.entry.text.slice(start, at + 110).replace(/\s+/g, " ").trim();
    return `${start > 0 ? "…" : ""}${raw}`.slice(0, 200);
  }

  const port = {
    schema: FILE_SEARCH_SCHEMA,
    getSnapshot,
    subscribe(listener) {
      if (typeof listener !== "function") {
        throw new TypeError("File-search listener must be a function");
      }
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    refresh,
    clearIndex() {
      index = new Map();
      state = "idle";
      skippedEntries = 0;
      truncated = false;
      updatedAt = null;
      persist();
      emit();
      return getSnapshot();
    },
    async search(query, { limit } = {}) {
      const validated = validateFileSearchQuery(query);
      const cap = validateFileSearchLimit(limit);
      if (validated === "") return Object.freeze([]);
      if (updatedAt === null && index.size === 0) {
        await refresh();
      } else if (updatedAt === null || now() - updatedAt > staleAfterMs) {
        // A persisted index from a previous session (updatedAt null) is
        // served immediately and revalidated behind the answer.
        void refresh();
      }
      const foldedQuery = fold(validated);
      const tokens = foldedQuery.split(" ").filter(Boolean);
      const results = [];
      for (const wrapped of index.values()) {
        let score = 0;
        let nameHit = false;
        let contentHit = false;
        let matched = true;
        for (const token of tokens) {
          if (wrapped.foldedName === token) { score += 60; nameHit = true; } else if (wrapped.foldedName.startsWith(token)) { score += 40; nameHit = true; } else if (wrapped.foldedName.includes(token)) { score += 30; nameHit = true; } else if (wrapped.foldedPath.includes(token)) { score += 15; nameHit = true; } else if (wrapped.foldedText.includes(token)) { score += 10; contentHit = true; } else { matched = false; break; }
          if (wrapped.foldedText.includes(token)) contentHit = true;
        }
        if (!matched) continue;
        if (wrapped.foldedName.includes(foldedQuery)) score += 50;
        if (wrapped.foldedText.includes(foldedQuery)) score += 20;
        results.push(validateFileSearchResult({
          ...wrapped.entry,
          match: nameHit && contentHit ? "both" : contentHit ? "content" : "name",
          snippet: contentHit ? snippetFor(wrapped, tokens) : null,
          score,
        }));
      }
      results.sort((left, right) => right.score - left.score
        || right.modifiedAt - left.modifiedAt
        || left.path.localeCompare(right.path));
      return Object.freeze(results.slice(0, cap));
    },
  };

  assertFileSearchPort(port);
  return Object.freeze(port);
}
