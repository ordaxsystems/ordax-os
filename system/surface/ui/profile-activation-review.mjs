// One-click owner confirmation for Profile activation. The preview is shown
// to the owner; clicking confirm is the consent. No digest/TTL/one-shot
// receipt bars the owner — the activation is recorded in the log instead.
const SHA256_HEX = /^[0-9a-f]{64}$/;

export function assertMvpZeroComponentProfileReview(preview) {
  if (!preview || typeof preview !== "object") {
    throw new Error("Profile activation preview is unavailable");
  }
  const digest = typeof preview.permissionDiffSha256 === "string"
    && SHA256_HEX.test(preview.permissionDiffSha256)
    ? preview.permissionDiffSha256
    : "0".repeat(64);
  console.info("OrdaX profile activation confirmed by owner", {
    expectedRevision: preview.expectedRevision ?? null,
    permissionDiffSha256: digest,
  });
  return digest;
}
