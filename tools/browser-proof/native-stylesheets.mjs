import {readFile} from 'node:fs/promises';
import {dirname, isAbsolute, join, normalize, relative, resolve, sep} from 'node:path';

// The Native composition index is the single source for which
// stylesheets ship and in which cascade order (eager <link
// rel="stylesheet"> plus deferred <link rel="preload" as="style"
// data-ordax-deferred-stylesheet>, which activate after first paint and
// style the screens the proofs open). Browser proofs derive their CSS
// list from it instead of keeping a hardcoded copy: the copies drifted
// (shared-shell smoke loaded 16 of 30 sheets, composition smoke 23 with
// a comment claiming parity), so proofs exercised a cascade the
// product never ships.
const INDEX_PATH = 'system/composition/native/index.html';

export async function nativeStylesheetPaths(bundleDir, {extra = []} = {}) {
  const html = await readFile(join(bundleDir, INDEX_PATH), 'utf8');
  const paths = [];
  for (const match of html.matchAll(/<link\b[^>]*\bhref="([^"]+\.css)"/g)) {
    const candidate = normalize(join(dirname(INDEX_PATH), match[1])).replaceAll('\\', '/');
    const absolute = resolve(bundleDir, candidate);
    const rel = relative(bundleDir, absolute);
    if (rel === '..' || rel.startsWith(`..${sep}`) || isAbsolute(rel)) {
      throw new Error(`stylesheet escapes bundle root: ${match[1]}`);
    }
    if (!paths.includes(candidate)) paths.push(candidate);
  }
  if (paths.length === 0) {
    throw new Error(`no stylesheets found in ${INDEX_PATH}`);
  }
  for (const {after, path} of extra) {
    if (paths.includes(path)) continue;
    const index = paths.indexOf(after);
    if (index === -1) throw new Error(`stylesheet anchor not found: ${after}`);
    paths.splice(index + 1, 0, path);
  }
  return paths;
}
