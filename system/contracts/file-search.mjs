import { validateFileSpacePath } from "./file-space.mjs";

// Local file search (ordax.file-search/1): name + bounded text content over
// the device-local file space. No account, no cloud, no host paths: only
// authorized logical paths, like recent-files. The index is a local cache
// that may be dropped at any time; it is never sync data.
export const FILE_SEARCH_SCHEMA = "ordax.file-search/1";
export const MAX_FILE_SEARCH_QUERY_CHARS = 256;
export const MAX_FILE_SEARCH_RESULTS = 100;
export const DEFAULT_FILE_SEARCH_RESULTS = 50;
export const MAX_FILE_SEARCH_INDEX_ENTRIES = 2000;
export const MAX_FILE_SEARCH_CONTENT_CHARS = 8192;
export const MAX_FILE_SEARCH_TOTAL_CONTENT_CHARS = 1500000;
export const MAX_FILE_SEARCH_SNIPPET_CHARS = 200;

const PERSISTENCE_SCOPES = new Set(["device", "session"]);
const INDEX_STATES = new Set(["idle", "indexing", "ready", "partial"]);
const MATCH_KINDS = new Set(["name", "content", "both"]);
const ENTRY_KINDS = new Set(["file", "directory"]);

// Directories that are caches, build output or dependency trees: indexing
// them only slows search down and surfaces noise the owner never wrote.
const IGNORED_SEGMENTS = new Set([
  "node_modules", "__pycache__", "cache", "caches", ".cache",
  "appdata", "programdata", "$recycle.bin", "system volume information",
]);
// Names that must never be indexed by name or content, wherever they live.
const SECRET_NAME = /(^\.env($|\.)|credential|secret|passwd|password|\.pem$|\.key$|\.p12$|\.pfx$|\.kdbx$|^id_(rsa|dsa|ecdsa|ed25519)($|\.)|\.keytab$)/i;

export function isIgnoredFileSearchPath(path) {
  if (typeof path !== "string") return true;
  const segments = path.split("/").filter(Boolean);
  return segments.some((segment) => {
    const lower = segment.toLowerCase();
    // Hidden entries (dotfiles/dotdirs: .ssh, .gnupg, .git, .env, app
    // state) are never indexed; the owner's visible files are the corpus.
    if (segment.startsWith(".")) return true;
    if (IGNORED_SEGMENTS.has(lower)) return true;
    return SECRET_NAME.test(segment);
  });
}

export function validateFileSearchQuery(value) {
  if (typeof value !== "string" || value.includes("\0")) {
    throw new TypeError("File-search query must be text");
  }
  const query = value.trim().replace(/\s+/g, " ");
  if (query.length > MAX_FILE_SEARCH_QUERY_CHARS) {
    throw new TypeError(`File-search query must contain at most ${MAX_FILE_SEARCH_QUERY_CHARS} characters`);
  }
  return query;
}

export function validateFileSearchLimit(value) {
  if (value === undefined || value === null) return DEFAULT_FILE_SEARCH_RESULTS;
  if (!Number.isInteger(value) || value < 1) {
    throw new TypeError("File-search limit must be a positive integer");
  }
  return Math.min(value, MAX_FILE_SEARCH_RESULTS);
}

export function validateFileSearchIndexEntry(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError("File-search index entry must be an object");
  }
  const path = validateFileSpacePath(value.path);
  if (path === "/") throw new TypeError("File-search index entry must identify an entry");
  if (isIgnoredFileSearchPath(path)) {
    throw new TypeError("File-search index entry path is ignored (secret/cache/hidden)");
  }
  const name = path.slice(path.lastIndexOf("/") + 1);
  if (value.name !== name) {
    throw new TypeError("File-search index entry name must match its logical path");
  }
  if (!ENTRY_KINDS.has(value.kind)) {
    throw new TypeError("File-search index entry kind is unsupported");
  }
  if (!Number.isInteger(value.size) || value.size < 0) {
    throw new TypeError("File-search index entry size must be a non-negative integer");
  }
  if (!Number.isSafeInteger(value.modifiedAt) || value.modifiedAt < 0) {
    throw new TypeError("File-search index entry modifiedAt must be a non-negative epoch millisecond");
  }
  const text = value.text ?? "";
  if (typeof text !== "string" || text.includes("\0")
    || text.length > MAX_FILE_SEARCH_CONTENT_CHARS) {
    throw new TypeError("File-search index entry text is outside the content boundary");
  }
  if (value.kind === "directory" && text !== "") {
    throw new TypeError("File-search directory entries carry no content");
  }
  return Object.freeze({
    path, name, kind: value.kind, size: value.size, modifiedAt: value.modifiedAt, text,
  });
}

export function validateFileSearchIndexEntries(value) {
  if (!Array.isArray(value) || value.length > MAX_FILE_SEARCH_INDEX_ENTRIES) {
    throw new TypeError(`File-search index must contain at most ${MAX_FILE_SEARCH_INDEX_ENTRIES} entries`);
  }
  const entries = value.map(validateFileSearchIndexEntry);
  if (new Set(entries.map((entry) => entry.path)).size !== entries.length) {
    throw new TypeError("File-search index entries must have unique logical paths");
  }
  const total = entries.reduce((sum, entry) => sum + entry.text.length, 0);
  if (total > MAX_FILE_SEARCH_TOTAL_CONTENT_CHARS) {
    throw new TypeError("File-search index content exceeds the local budget");
  }
  return Object.freeze(entries);
}

export function validateFileSearchResult(value) {
  const entry = validateFileSearchIndexEntry({ ...value, text: "" });
  if (!MATCH_KINDS.has(value.match)) {
    throw new TypeError("File-search result match kind is unsupported");
  }
  const snippet = value.snippet ?? null;
  if (snippet !== null && (typeof snippet !== "string"
    || snippet.length > MAX_FILE_SEARCH_SNIPPET_CHARS)) {
    throw new TypeError("File-search result snippet is outside the boundary");
  }
  if (!Number.isFinite(value.score)) {
    throw new TypeError("File-search result score must be a number");
  }
  return Object.freeze({
    path: entry.path, name: entry.name, kind: entry.kind,
    size: entry.size, modifiedAt: entry.modifiedAt,
    match: value.match, snippet, score: value.score,
  });
}

export function validateFileSearchSnapshot(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError("File-search snapshot must be an object");
  }
  if (!PERSISTENCE_SCOPES.has(value.persistence)) {
    throw new TypeError("File-search persistence must be device or session");
  }
  if (!INDEX_STATES.has(value.state)) {
    throw new TypeError("File-search state is unsupported");
  }
  for (const field of ["indexedEntries", "skippedEntries"]) {
    if (!Number.isInteger(value[field]) || value[field] < 0) {
      throw new TypeError(`File-search ${field} must be a non-negative integer`);
    }
  }
  if (value.updatedAt !== null
    && (!Number.isSafeInteger(value.updatedAt) || value.updatedAt < 0)) {
    throw new TypeError("File-search updatedAt must be null or an epoch millisecond");
  }
  return Object.freeze({
    persistence: value.persistence,
    state: value.state,
    indexedEntries: value.indexedEntries,
    skippedEntries: value.skippedEntries,
    truncated: value.truncated === true,
    updatedAt: value.updatedAt,
  });
}

export function assertFileSearchPort(port) {
  if (!port || typeof port !== "object" || port.schema !== FILE_SEARCH_SCHEMA) {
    throw new TypeError("A compatible file-search port is required");
  }
  for (const method of ["search", "refresh", "clearIndex", "getSnapshot", "subscribe"]) {
    if (typeof port[method] !== "function") {
      throw new TypeError(`File-search port must implement ${method}()`);
    }
  }
  validateFileSearchSnapshot(port.getSnapshot());
  return port;
}
