#!/bin/sh
# ABOUTME: Packages the Agentelier site and its video handler as a Cloudflare Worker.
# ABOUTME: Stages each release separately so stale assets cannot reach the two public domains.
set -eu

if [ "$#" -ne 1 ] || { [ "$1" != "--dry-run" ] && [ "$1" != "--production" ]; }; then
    echo "Usage: $0 --dry-run | --production" >&2
    exit 2
fi
: "${CLOUDFLARE_ACCOUNT_ID:?Set CLOUDFLARE_ACCOUNT_ID to the target account ID}"

cd "$(dirname "$0")"
if [ ! -s dist/index.html ]; then
    echo "Run pnpm build in website/ before deploying." >&2
    exit 1
fi

mkdir -p .cloudflare
stage=$(mktemp -d "$PWD/.cloudflare/release.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
output="$stage/.cloudflare/output/v0"
worker="$output/workers/default"
mkdir -p "$worker/assets" "$worker/bundle"
cp films.js "$worker/bundle/films.js"
cp -R dist/. "$worker/assets/"
echo '{"buildContext":{"isPreview":false}}' > "$output/config.json"
cat > "$worker/worker.config.json" <<'JSON'
{
  "name": "agentelier",
  "compatibilityDate": "2026-03-01",
  "manifest": {"type": "partial", "mainModule": "films.js", "modules": {}},
  "env": {"ASSETS": {"type": "assets"}},
  "assets": {"runWorkerFirst": ["/films/worktrees.mp4", "/films/handover.mp4"]},
  "domains": ["agentelier.dev", "www.agentelier.dev"]
}
JSON

cd "$stage"
if [ "$1" = "--dry-run" ]; then
    cf deploy --prebuilt --dry-run
else
    cf deploy --prebuilt
fi
