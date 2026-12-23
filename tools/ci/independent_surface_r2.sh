#!/usr/bin/env bash
# Canonical SSOT for immutable, verified Surface EROFS transfers to/from R2.
# Independent Surface and OS release composition use this transport and the same
# independent_surface_component_cache.py checksum/fingerprint verifier.
set -euo pipefail
operation=${1:?usage: independent_surface_r2.sh restore|publish}
case "$operation" in
  -h|--help)
    echo 'usage: independent_surface_r2.sh restore|publish'
    echo 'Env: RUNNER_TEMP ORDAX_R2_ACCOUNT_ID ORDAX_R2_BUCKET ORDAX_SURFACE_FINGERPRINT'
    echo '     ORDAX_R2_ACCESS_KEY_ID ORDAX_R2_SECRET_ACCESS_KEY (optional; absence skips with warning)'
    echo '     restore also requires GITHUB_OUTPUT and ORDAX_SOURCE_COMMIT'
    exit 0
    ;;
esac
# Keep R2 credentials out of curl argv (visible in the runner process list):
# pass them via a 0600 curl config file under RUNNER_TEMP, removed on exit.
r2_curl_config=''
cleanup_r2_curl_config() {
  if [ -n "$r2_curl_config" ]; then
    rm -f "$r2_curl_config"
  fi
}
trap cleanup_r2_curl_config EXIT
make_r2_curl_config() {
  local access_key_id secret_access_key
  access_key_id=${ORDAX_R2_ACCESS_KEY_ID//\\/\\\\}
  access_key_id=${access_key_id//\"/\\\"}
  secret_access_key=${ORDAX_R2_SECRET_ACCESS_KEY//\\/\\\\}
  secret_access_key=${secret_access_key//\"/\\\"}
  r2_curl_config="$(mktemp "$RUNNER_TEMP/ordax-r2-curl.XXXXXX")"
  chmod 600 "$r2_curl_config"
  printf 'user = "%s:%s"\n' "$access_key_id" "$secret_access_key" > "$r2_curl_config"
}
: "${RUNNER_TEMP:?}"
: "${ORDAX_R2_ACCOUNT_ID:?}"
: "${ORDAX_R2_BUCKET:?}"
: "${ORDAX_SURFACE_FINGERPRINT:?}"
case "$ORDAX_SURFACE_FINGERPRINT" in
  ''|*[!0-9a-f]*) echo 'invalid Surface input fingerprint' >&2; exit 2 ;;
esac
[ "${#ORDAX_SURFACE_FINGERPRINT}" -eq 64 ] || { echo 'invalid Surface input fingerprint length' >&2; exit 2; }
# Read one immutable Surface manifest in the parent shell's exit-status scope.
# Process substitution (mapfile < <(python3 ...)) discards Python failures:
# the caller could otherwise publish a manifest without its two blob objects.
surface_manifest_rows() {
  local manifest_file="$1" mode="$2"
  python3 - "$manifest_file" "$mode" <<'PY'
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from tools.ci.independent_surface_component_cache import FINGERPRINT_VERSION

manifest_path = Path(sys.argv[1])
mode = sys.argv[2]
if mode not in ("restore", "publish"):
    raise SystemExit("unsupported Surface manifest operation")
if manifest_path.is_symlink() or not manifest_path.is_file():
    raise SystemExit("unsafe or missing Surface manifest")
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
if not isinstance(manifest, dict):
    raise SystemExit("invalid Surface manifest object")
if manifest.get("$schema") != "prototype-ordax.independent-surface-component-cache/1":
    raise SystemExit("unexpected Surface manifest schema")
if manifest.get("fingerprint_version") != FINGERPRINT_VERSION:
    raise SystemExit("unexpected Surface fingerprint version")
if manifest.get("input_fingerprint") != os.environ["ORDAX_SURFACE_FINGERPRINT"]:
    raise SystemExit("Surface manifest fingerprint mismatch")
expected = ("provenance.json", "native-surface-runtime.erofs")
artifacts = manifest.get("artifacts")
if not isinstance(artifacts, dict) or set(artifacts) != set(expected):
    raise SystemExit("Surface manifest artifact inventory mismatch")
rows = []
for name in expected:
    entry = artifacts[name]
    if not isinstance(entry, dict):
        raise SystemExit(f"invalid Surface artifact metadata: {name}")
    digest = entry.get("sha256")
    size = entry.get("size")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise SystemExit(f"invalid Surface digest: {name}")
    if type(size) is not int or size < 1:
        raise SystemExit(f"invalid Surface artifact size: {name}")
    if mode == "publish":
        path = manifest_path.parent / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise SystemExit(f"Surface artifact missing, unsafe or changed size: {name}")
        actual = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                actual.update(chunk)
        if actual.hexdigest() != digest:
            raise SystemExit(f"Surface artifact bytes differ from manifest: {name}")
    rows.append(f"{name}\t{digest}")
for row in rows:
    print(row)
PY
}

restore_surface() {
set -euo pipefail
printf 'hit=false\n' >> "$GITHUB_OUTPUT"
if [ -z "${ORDAX_R2_ACCESS_KEY_ID:-}" ] || [ -z "${ORDAX_R2_SECRET_ACCESS_KEY:-}" ]; then
  echo '::warning::Durable R2 restore skipped: ORDAX_R2_ACCESS_KEY_ID/ORDAX_R2_SECRET_ACCESS_KEY are not configured for this job, so the durable Surface store was not consulted. An exact GitHub cache hit or trusted persistent producer is required.'
  exit 0
fi

make_r2_curl_config
out="$RUNNER_TEMP/ordax-independent-surface"
case "$out" in
  "$RUNNER_TEMP"/*) ;;
  *) echo 'refusing to remove Surface staging outside RUNNER_TEMP' >&2; exit 1 ;;
esac
rm -rf "$out"
mkdir -p "$out"
endpoint="https://${ORDAX_R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
prefix='ci/surface-runtime/v1'
manifest_key="${prefix}/manifests/${ORDAX_SURFACE_FINGERPRINT}.json"

r2_get() {
  key="$1"
  destination="$2"
  tmp="${destination}.partial"
  rm -f "$tmp"
  code="$(curl --silent --show-error --retry 3 --retry-all-errors \
    --connect-timeout 15 --max-time 600 \
    --aws-sigv4 'aws:amz:auto:s3' \
    --config "$r2_curl_config" \
    --output "$tmp" --write-out '%{http_code}' \
    "${endpoint}/${ORDAX_R2_BUCKET}/${key}" || true)"
  case "$code" in
    200)
      mv "$tmp" "$destination"
      return 0
      ;;
    404)
      rm -f "$tmp"
      return 44
      ;;
    *)
      rm -f "$tmp"
      echo "R2 GET failed for ${key}: HTTP ${code}" >&2
      return 1
      ;;
  esac
}

if r2_get "$manifest_key" "$out/.ordax-independent-surface-cache.json"; then
  :
else
  status=$?
  if [ "$status" -eq 44 ]; then
    echo 'Durable R2 Surface artifact miss; a fresh build is required.'
    rm -rf "$out"
    mkdir -p "$out"
    exit 0
  fi
  exit "$status"
fi

# Command substitution propagates the validator's failure to this shell.
if ! rows="$(surface_manifest_rows "$out/.ordax-independent-surface-cache.json" restore)"; then
  echo "Rejecting unverified durable Surface manifest before downloading blobs." >&2
  exit 1
fi
mapfile -t artifact_rows <<< "$rows"
if [ "${#artifact_rows[@]}" -ne 2 ]; then
  echo "Durable Surface manifest did not declare both required blobs." >&2
  exit 1
fi
for row in "${artifact_rows[@]}"; do
  name="${row%%$'\t'*}"
  digest="${row#*$'\t'}"
  blob_key="${prefix}/blobs/sha256/${digest}"
  if ! r2_get "$blob_key" "$out/$name"; then
    echo "Durable Surface manifest exists but blob is unavailable: ${name}" >&2
    exit 1
  fi
done

python3 tools/ci/independent_surface_component_cache.py verify \
  --out "$out" \
  --integration-commit "$ORDAX_SOURCE_COMMIT" \
  --cache-hit true \
  --receipt "$RUNNER_TEMP/independent-surface-component-reuse.json"
printf 'hit=true\n' >> "$GITHUB_OUTPUT"
echo 'Restored cryptographically verified Surface bytes from durable R2 store.'

}
publish_surface() {
set -euo pipefail
if [ -z "${ORDAX_R2_ACCESS_KEY_ID:-}" ] || [ -z "${ORDAX_R2_SECRET_ACCESS_KEY:-}" ]; then
  echo '::warning::Durable R2 publication skipped: ORDAX_R2_ACCESS_KEY_ID/ORDAX_R2_SECRET_ACCESS_KEY are not configured for this job, so the verified Surface component was NOT written to the durable R2 store. The verified GitHub cache remains usable.'
  exit 0
fi

make_r2_curl_config
out="$RUNNER_TEMP/ordax-independent-surface"
manifest="$out/.ordax-independent-surface-cache.json"
endpoint="https://${ORDAX_R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
prefix='ci/surface-runtime/v1'
manifest_key="${prefix}/manifests/${ORDAX_SURFACE_FINGERPRINT}.json"

r2_status() {
  key="$1"
  curl --silent --show-error --retry 3 --retry-all-errors \
    --connect-timeout 15 --max-time 600 \
    --aws-sigv4 'aws:amz:auto:s3' \
    --config "$r2_curl_config" \
    --head --output /dev/null --write-out '%{http_code}' \
    "${endpoint}/${ORDAX_R2_BUCKET}/${key}" || true
}

# A 412 response means another publisher won the immutable manifest key.
# A fingerprint alone does not authorize accepting DIFFERENT manifest bytes.
r2_assert_same_manifest() {
  local existing_manifest="$RUNNER_TEMP/existing-independent-surface-r2-manifest.json"
  local code
  code="$(curl --silent --show-error --retry 3 --retry-all-errors \
    --connect-timeout 15 --max-time 120 \
    --aws-sigv4 'aws:amz:auto:s3' \
    --config "$r2_curl_config" \
    --output "$existing_manifest" --write-out '%{http_code}' \
    "${endpoint}/${ORDAX_R2_BUCKET}/${manifest_key}" || true)"
  if [ "$code" != 200 ] || ! cmp -s "$manifest" "$existing_manifest"; then
    echo 'R2 fingerprint manifest already exists with different bytes or cannot be verified; refusing overwrite.' >&2
    return 1
  fi
}

# An immutable SHA-256 key is an identity claim, not proof that a
# pre-existing R2 object contains the bytes named by that key. Stream and
# authenticate the object on any HEAD 200 or conditional PUT 412. Do not
# materialize a second potentially huge EROFS in the runner workspace.
r2_assert_same_blob() {
  local key="$1" expected="${key##*/}" actual
  case "$expected" in
    ''|*[!0-9a-f]*) echo 'invalid immutable Surface blob digest' >&2; return 1 ;;
  esac
  if [ "${#expected}" -ne 64 ]; then
    echo 'invalid immutable Surface blob digest length' >&2
    return 1
  fi
  if ! actual="$(curl --fail --silent --show-error --retry 3 --retry-all-errors \
    --connect-timeout 15 --max-time 600 \
    --aws-sigv4 'aws:amz:auto:s3' \
    --config "$r2_curl_config" \
    "${endpoint}/${ORDAX_R2_BUCKET}/${key}" | sha256sum)"; then
    echo "R2 existing Surface blob could not be authenticated: $key" >&2
    return 1
  fi
  actual="${actual%% *}"
  if [ "$actual" != "$expected" ]; then
    echo "R2 existing Surface blob SHA-256 differs from immutable key: $key" >&2
    return 1
  fi
}

r2_put_immutable() {
  key="$1"
  file="$2"
  code="$(r2_status "$key")"
  if [ "$code" = 200 ]; then
    if [ "$key" = "$manifest_key" ]; then
      r2_assert_same_manifest || return 1
    else
      r2_assert_same_blob "$key" || return 1
    fi
    echo "Verified durable object already exists: $key"
    return 0
  fi
  if [ "$code" != 404 ]; then
    echo "R2 HEAD failed for ${key}: HTTP ${code}" >&2
    return 1
  fi
  code="$(curl --silent --show-error --retry 3 --retry-all-errors \
    --connect-timeout 15 --max-time 600 \
    --aws-sigv4 'aws:amz:auto:s3' \
    --config "$r2_curl_config" \
    --header 'If-None-Match: *' \
    --upload-file "$file" --output /dev/null --write-out '%{http_code}' \
    "${endpoint}/${ORDAX_R2_BUCKET}/${key}" || true)"
  case "$code" in
    200|201|204)
      return 0
      ;;
    412)
      # Both winners must be authenticated: manifests byte-for-byte and
      # blobs by the SHA-256 promised in their immutable object keys.
      if [ "$key" = "$manifest_key" ]; then
        r2_assert_same_manifest || return 1
      else
        r2_assert_same_blob "$key" || return 1
      fi
      echo "Verified durable object won publication race: $key"
      return 0
      ;;
    *)
      echo "R2 immutable PUT failed for ${key}: HTTP ${code}" >&2
      return 1
      ;;
  esac
}

# Validate schema, input fingerprint and both local SHA-256 digests
# before ANY immutable R2 write. An invalid manifest cannot become permanent.
if ! rows="$(surface_manifest_rows "$manifest" publish)"; then
  echo "Refusing durable Surface publication without verified local bytes." >&2
  exit 1
fi
mapfile -t artifact_rows <<< "$rows"
if [ "${#artifact_rows[@]}" -ne 2 ]; then
  echo "Refusing publication with an incomplete Surface blob inventory." >&2
  exit 1
fi
for row in "${artifact_rows[@]}"; do
  name="${row%%$'\t'*}"
  digest="${row#*$'\t'}"
  r2_put_immutable "${prefix}/blobs/sha256/${digest}" "$out/$name"
done

manifest_status="$(r2_status "$manifest_key")"
if [ "$manifest_status" = 200 ]; then
  r2_assert_same_manifest
elif [ "$manifest_status" = 404 ]; then
  r2_put_immutable "$manifest_key" "$manifest"
else
  echo "R2 HEAD failed for manifest: HTTP ${manifest_status}" >&2
  exit 1
fi
echo 'Verified Surface ensured in durable content-addressed R2 store.'

}
case "$operation" in
  restore)
    : "${GITHUB_OUTPUT:?}"
    : "${ORDAX_SOURCE_COMMIT:?}"
    restore_surface
    ;;
  publish) publish_surface ;;
  *) echo 'unsupported R2 operation' >&2; exit 2 ;;
esac
