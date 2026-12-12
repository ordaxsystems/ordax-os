export const IDENTITY_CREDENTIALS_SCHEMA = "ordax.identity-credentials/1";
export const REGISTRATION_POLICY_SCHEMA = "prototype-ordax.registration-legal-policy/1";

// Single owner of email identity shape. Surrounding whitespace is trimmed,
// the domain (case-insensitive) is lowercased and the whole address is NFC;
// the local part keeps its case because only the gateway may fold it.
// Anything the HTML email field would refuse (inner whitespace, a second
// "@", empty local/domain labels, dot/hyphen label edges) is refused here
// too, so every surface and the remembered-email store agree.
const EMAIL_LOCAL = /^[\p{L}\p{N}!#$%&'*+\-/=?^_`{|}~.]+$/u;
const EMAIL_LABEL = /^[\p{L}\p{N}](?:[\p{L}\p{N}-]*[\p{L}\p{N}])?$/u;

export function normalizeIdentityEmail(value) {
  if (typeof value !== "string") return null;
  const email = value.trim().normalize("NFC");
  if (email.length < 3 || email.length > 320) return null;
  const at = email.indexOf("@");
  if (at < 1 || at !== email.lastIndexOf("@")) return null;
  const local = email.slice(0, at);
  const domain = email.slice(at + 1).toLowerCase();
  if (local.length > 64 || !EMAIL_LOCAL.test(local)
      || local.startsWith(".") || local.endsWith(".") || local.includes("..")) {
    return null;
  }
  if (domain.length < 1 || domain.length > 253) return null;
  const labels = domain.split(".");
  if (labels.some((label) => label.length < 1 || label.length > 63
      || !EMAIL_LABEL.test(label))) {
    return null;
  }
  return `${local}@${domain}`;
}

function validHttpsDocumentUrl(value) {
  if (typeof value !== "string") return false;
  try {
    const url = new URL(value);
    return (
      url.protocol === "https:"
      && !url.username
      && !url.password
      && !url.search
      && !url.hash
    );
  } catch {
    return false;
  }
}

function validLegalDocument(value) {
  return (
    value
    && typeof value === "object"
    && typeof value.version === "string"
    && /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(value.version)
    && typeof value.effectiveDate === "string"
    && /^\d{4}-\d{2}-\d{2}$/.test(value.effectiveDate)
    && typeof value.sha256 === "string"
    && /^[0-9a-f]{64}$/.test(value.sha256)
    && validHttpsDocumentUrl(value.url)
  );
}

export function validateRegistrationPolicy(value) {
  if (
    !value
    || typeof value !== "object"
    || value.$schema !== REGISTRATION_POLICY_SCHEMA
    || value.active !== true
    || typeof value.registrationEnabled !== "boolean"
    || (value.publicRegistrationEnabled !== undefined && typeof value.publicRegistrationEnabled !== "boolean")
    || typeof value.policyId !== "string"
    || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value.policyId)
    || !validLegalDocument(value.privacy)
    || !validLegalDocument(value.terms)
  ) {
    throw new TypeError("Registration legal policy is invalid");
  }
  return Object.freeze({
    schema: REGISTRATION_POLICY_SCHEMA,
    policyId: value.policyId.toLowerCase(),
    registrationEnabled: value.registrationEnabled,
    publicRegistrationEnabled: value.publicRegistrationEnabled === true,
    privacy: Object.freeze({ ...value.privacy }),
    terms: Object.freeze({ ...value.terms }),
  });
}

// An OOBE acceptance applies only to the exact legal documents that were shown.
export function sameRegistrationLegalPolicy(left, right) {
  if (!left || !right || left.schema !== REGISTRATION_POLICY_SCHEMA || right.schema !== REGISTRATION_POLICY_SCHEMA) {
    return false;
  }
  if (!left.privacy || !left.terms || !right.privacy || !right.terms) return false;
  if (left.registrationEnabled !== true || right.registrationEnabled !== true || left.policyId !== right.policyId) {
    return false;
  }
  return ["privacy", "terms"].every((document) =>
    ["version", "effectiveDate", "sha256", "url"].every(
      (field) => left[document]?.[field] === right[document]?.[field],
    ),
  );
}

export function validateIdentityCredentialInput(value) {
  if (!value || typeof value !== "object") {
    throw new TypeError("Identity credentials are required");
  }
  const email = normalizeIdentityEmail(value.email);
  const password = value.password;
  if (email === null) {
    throw new TypeError("Identity email is invalid");
  }
  if (typeof password !== "string" || password.length < 1 || password.length > 1024 || password.includes("\0")) {
    throw new TypeError("Identity password is invalid");
  }
  return Object.freeze({ email, password });
}

export function validateIdentityRegistrationInput(value) {
  const credentials = validateIdentityCredentialInput(value);
  if (value.legalAccepted !== true) {
    throw new TypeError("Registration legal acceptance is required");
  }
  return Object.freeze({ ...credentials, legalAccepted: true });
}

export function assertIdentityCredentialsPort(port) {
  if (!port || typeof port !== "object" || port.schema !== IDENTITY_CREDENTIALS_SCHEMA) {
    throw new TypeError("A compatible identity credentials port is required");
  }
  if (typeof port.signIn !== "function" || typeof port.register !== "function") {
    throw new TypeError("Identity credentials port must implement signIn() and register()");
  }
  if (port.registrationPolicy !== undefined && typeof port.registrationPolicy !== "function") {
    throw new TypeError("Identity credentials registrationPolicy must be a function when present");
  }
  return port;
}
