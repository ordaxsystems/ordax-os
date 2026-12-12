import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, symlink, utimes, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import {
  reapStaleDesktopStoreCatalogScratch,
  withDesktopStoreCatalogWatermark,
} from "../system/adapters/desktop/verified-store-catalog-host.mjs";

const HOUR = 3600_000;

async function aged(path, msAgo, now = Date.now()) {
  const when = new Date(now - msAgo);
  await utimes(path, when, when);
}

async function storeDir() {
  const userData = await mkdtemp(join(tmpdir(), "ordax-catalog-reap-"));
  const store = join(userData, "Store");
  await mkdir(store, { recursive: true });
  return { userData, store };
}

async function plantScratch(store, msAgo) {
  const remote = join(store, ".catalog-remote-deadbeef.tmp");
  await writeFile(remote, "interrupted envelope");
  await aged(remote, msAgo);
  const watermarkTmp = join(store, "catalog-watermark.json.deadbeef.tmp");
  await writeFile(watermarkTmp, "interrupted watermark");
  await aged(watermarkTmp, msAgo);
  const scratch = join(store, ".verified-deadbeef");
  await mkdir(scratch);
  await writeFile(join(scratch, "catalog.json"), "{}");
  await aged(scratch, msAgo);
  return { remote, watermarkTmp, scratch };
}

test("stale catalog scratch from an interrupted read is reaped, live state preserved", async () => {
  const { store } = await storeDir();
  await plantScratch(store, HOUR);
  await writeFile(join(store, "catalog-envelope.json"), "{}\n");
  await writeFile(join(store, "catalog-watermark.json"), "{}\n");
  const lock = join(store, "catalog-watermark.json.lock");
  await mkdir(lock);
  await aged(lock, HOUR);

  const removed = await reapStaleDesktopStoreCatalogScratch(store);
  assert.equal(removed, 3);
  assert.deepEqual((await readdir(store)).sort(), [
    "catalog-envelope.json", "catalog-watermark.json", "catalog-watermark.json.lock",
  ]);
});

test("young scratch of a live read and symlinks are never reaped", async () => {
  const { store } = await storeDir();
  await plantScratch(store, 5_000);
  const target = join(store, "catalog-envelope.json");
  await writeFile(target, "{}\n");
  const linkPath = join(store, ".catalog-remote-link.tmp");
  await symlink(target, linkPath);
  await aged(linkPath, HOUR).catch(() => {});

  const removed = await reapStaleDesktopStoreCatalogScratch(store);
  assert.equal(removed, 0);
  const names = await readdir(store);
  assert.ok(names.includes(".catalog-remote-deadbeef.tmp"));
  assert.ok(names.includes(".verified-deadbeef"));
  assert.ok(names.includes(".catalog-remote-link.tmp"));
});

test("a watermark session reaps stale scratch before running its task", async () => {
  const { userData, store } = await storeDir();
  await plantScratch(store, HOUR);
  await writeFile(join(store, "catalog-watermark.json"), JSON.stringify({
    schema: "ordax.store-catalog-watermark/1", sequence: 7,
    catalogSha256: "a".repeat(64),
  }) + "\n");

  let seen = null;
  await withDesktopStoreCatalogWatermark(userData, async current => { seen = current; });
  assert.equal(seen.sequence, 7);
  assert.deepEqual((await readdir(store)).sort(), ["catalog-watermark.json"]);
});

test("missing Store directory is tolerated", async () => {
  const gone = join(tmpdir(), "ordax-catalog-reap-missing-" + process.pid);
  assert.equal(await reapStaleDesktopStoreCatalogScratch(gone), 0);
});
