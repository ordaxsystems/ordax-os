export const MAX_DIAGNOSTIC_TEXT = 1000;

// Redact before truncating so a secret that starts inside the kept window
// cannot survive as a partial value, but bound the scanned input first so a
// hostile host string cannot make redaction unbounded work.
const MAX_DIAGNOSTIC_SCAN = MAX_DIAGNOSTIC_TEXT * 16;

// Compound key names (access_token, client-secret, x-api-key, ...) and the
// Portuguese product vocabulary are part of the same policy: a diagnostic
// bundle is copied/exported by the user, so any of these shapes leaking is a
// credential disclosure, not a formatting detail.
const SECRET_KEY = String.raw`(?:[a-z0-9]+[-_])*(?:psk|passphrase|token|secret|password|passwd|senha|credential|credentials|api[-_]?key|apikey|authorization|auth|cookie|session|pin|otp|private[-_]?key|access[-_]?key)`;

const REDACTIONS = [
  // PEM private-key material, including a truncated block with no END line.
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)/g, "[private-key]"],
  // Credentials embedded in a URL authority: scheme://user:pass@host
  [/\b([a-z][a-z0-9+.-]*:\/\/)[^\s/@]+@/gi, "$1[redacted]@"],
  // Authorization schemes. Basic requires a base64-looking value containing
  // a digit or padding so prose like "Basic authentication failed" survives.
  [/\bBearer\s+[A-Za-z0-9._~+/=:-]+/gi, "Bearer [redacted]"],
  [/\bBasic\s+(?=[A-Za-z0-9+/=]*[0-9+/=])[A-Za-z0-9+/=]{8,}/g, "Basic [redacted]"],
  // key=value / key: value, with quoted or unquoted keys and values, which
  // covers JSON payloads ("password":"...") as well as plain assignments.
  [
    new RegExp(
      String.raw`(["']?\b${SECRET_KEY}\b["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;\]}]+)`,
      "gi",
    ),
    "$1[redacted]",
  ],
  // CLI flag form: --password value
  [new RegExp(String.raw`(--${SECRET_KEY}\s+)[^\s]+`, "gi"), "$1[redacted]"],
  // Bare JWTs and well-known provider token shapes.
  [/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, "[jwt]"],
  [
    /\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|glpat-[A-Za-z0-9_-]{20,})\b/g,
    "[redacted]",
  ],
  // User home paths on every supported host shape.
  [/\b[A-Z]:\\Users\\[^\\\s]+/gi, "[user-path]"],
  [/\/home\/[^/\s]+/g, "/home/[user]"],
  [/\/Users\/[^/\s]+/g, "/Users/[user]"],
  [/\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi, "[email]"],
  [/\b(?:\d{1,3}\.){3}\d{1,3}\b/g, "[ip]"],
  [/\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b/g, "[mac]"],
];

// IPv6 needs a guard so clock times (12:30:45) are not redacted as addresses:
// only redact when the candidate uses "::" compression or a hex letter group.
const IPV6_CANDIDATE = /\b(?:[0-9a-fA-F]{1,4}:){1,7}:(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4})*)?\b|\b(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}\b|\b::(?:[0-9a-fA-F]{1,4}:)*[0-9a-fA-F]{1,4}\b/g;

export function redactDiagnosticText(value) {
  if (value === undefined || value === null || value === "") return "";
  if (typeof value !== "string") {
    throw new TypeError("Diagnostic text must be a string");
  }

  let text = value.slice(0, MAX_DIAGNOSTIC_SCAN);
  for (const [pattern, replacement] of REDACTIONS) {
    text = text.replace(pattern, replacement);
  }
  text = text.replace(IPV6_CANDIDATE, (candidate) =>
    candidate.includes("::") || /[a-fA-F]/.test(candidate) ? "[ip]" : candidate);
  return text.slice(0, MAX_DIAGNOSTIC_TEXT);
}
