import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readdir, rm, utimes, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import {
  acquireDesktopStoreArtifacts,
  reapInterruptedArtifactStaging,
} from "../system/adapters/desktop/store-artifact-transport.mjs";

const PAYLOAD = Buffer.from("verified-package-bytes");
const SHA256 = createHash("sha256").update(PAYLOAD).digest("hex");
const IDENTITY = { name: "notes.zip", sha256: SHA256, size: PAYLOAD.length };
const CANDIDATE = {
  artifacts: {
    package: IDENTITY, release: IDENTITY,
    compatibility: IDENTITY, componentEnvelope: IDENTITY,
  },
};
const STALE_NAME = ".store-artifact-11111111-2222-3333-4444-555555555555.tmp";
const YOUNG_NAME = ".store-artifact-66666666-7777-8888-9999-000000000000.tmp";

async function cacheFixture(t) {
  const userData = await mkdtemp(join(tmpdir(), "ordax-store-transport-"));
  t.after(() => rm(userData, { recursive: true, force: true }));
  const hashes = join(userData, "Store", "artifacts", "v1", "sha256");
  const parent = join(hashes, SHA256.slice(0, 2));
  await mkdir(parent, { recursive: true });
  await writeFile(join(parent, SHA256), PAYLOAD);
  return { userData, hashes, parent };
}

async function plantStaging(parent, name, ageMs) {
  const path = join(parent, name);
  await writeFile(path, Buffer.alloc(1024, 7));
  if (ageMs > 0) {
    const when = new Date(Date.now() - ageMs);
    await utimes(path, when, when);
  }
  return path;
}

test("interrupted publication staging is reaped by the next acquisition", async (t) => {
  const { userData, parent } = await cacheFixture(t);
  await plantStaging(parent, STALE_NAME, 24 * 3600 * 1000);
  await plantStaging(parent, YOUNG_NAME, 0);

  let fetches = 0;
  const resolved = await acquireDesktopStoreArtifacts({
    userData,
    baseOrigin: "https://store.example.test/base/",
    candidate: CANDIDATE,
    fetchImpl: async () => { fetches += 1; throw Error("network must not be used"); },
  });

  assert.equal(fetches, 0, "cached artifact resolves without network");
  for (const role of ["package", "release", "compatibility", "componentEnvelope"]) {
    assert.ok(resolved[role].endsWith(SHA256), `${role} resolves to the cached artifact`);
  }
  const entries = (await readdir(parent)).sort();
  assert.deepEqual(entries, [YOUNG_NAME, SHA256].sort(),
    "stale staging is removed; live staging and the cached artifact stay");
});

test("reap removes only old regular staging files", async (t) => {
  const { hashes, parent } = await cacheFixture(t);
  await plantStaging(parent, STALE_NAME, 24 * 3600 * 1000);
  await plantStaging(parent, YOUNG_NAME, 0);
  const other = join(parent, "unrelated.tmp");
  await writeFile(other, Buffer.alloc(8));
  const longAgo = new Date(Date.now() - 24 * 3600 * 1000);
  await utimes(other, longAgo, longAgo);

  const removed = await reapInterruptedArtifactStaging(hashes);
  assert.deepEqual(removed, [STALE_NAME]);
  const entries = (await readdir(parent)).sort();
  assert.deepEqual(entries, [YOUNG_NAME, SHA256, "unrelated.tmp"].sort());
});

test("reap tolerates a missing cache tree", async () => {
  const missing = join(tmpdir(), "ordax-store-transport-absent", "sha256");
  assert.deepEqual(await reapInterruptedArtifactStaging(missing), []);
});
