// Single owner of Store presentation hash-route parsing. A forged or stale
// deep link never opens a route it does not name: unknown hashes land on
// Discover and the caller normalizes the URL to the canonical hash, so the
// address bar never claims a destination the screen is not showing.
export function parseStoreRouteHash(rawHash, { hasItem, sectionIds, collectionIds }) {
  let hash;
  try {
    hash = decodeURIComponent(String(rawHash ?? "").replace(/^#/, ""));
  } catch {
    hash = "";
  }
  if (hash.startsWith("item=") && hasItem(hash.slice(5))) {
    const itemId = hash.slice(5);
    return { route: "detail", itemId, canonical: `#item=${encodeURIComponent(itemId)}` };
  }
  if (hash.startsWith("collection=") && collectionIds.includes(hash.slice(11))) {
    const collection = hash.slice(11);
    return { route: "collection", collection, canonical: `#collection=${collection}` };
  }
  if (sectionIds.includes(hash)) {
    return { route: hash, canonical: `#${hash}` };
  }
  return { route: "discover", canonical: "#discover" };
}
