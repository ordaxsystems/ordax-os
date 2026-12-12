export const MAX_DIAGNOSTIC_TEXT = 1000;

export function redactDiagnosticText(value) {
  if (value === undefined || value === null || value === "") return "";
  if (typeof value !== "string") {
    throw new TypeError("Diagnostic text must be a string");
  }

  return value
    .slice(0, MAX_DIAGNOSTIC_TEXT)
    .replace(/\bBearer\s+[A-Za-z0-9._~+\/=:-]+/gi, "Bearer [redacted]")
    .replace(/"?\b([a-z0-9_-]*(?:psk|passphrase|password|passwd|secret|token|api[-_]?key|authorization|cookie|pin)[a-z0-9_-]*)"?\s*[:=]\s*("[^"]*"|'[^']*'|[^\s,;}]+)/gi, "$1=[redacted]")
    .replace(/\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\b/g, "[redacted]")
    .replace(/([a-z][a-z0-9+.-]*:\/\/)[^/@\s:]+:[^/@\s]+@/gi, "$1[redacted]@")
    .replace(/\b[A-Z]:\\Users\\[^\\\s]+/gi, "[user-path]")
    .replace(/\/home\/[^/\s]+/g, "/home/[user]")
    .replace(/\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi, "[email]")
    .replace(/\b(?:\d{1,3}\.){3}\d{1,3}\b/g, "[ip]");
}
