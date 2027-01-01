#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
base=${1:-origin/main}
changed=$(git diff --no-renames --name-only "$base" --)
docs=(README.md FEATURES.md ARCHITECTURE.md CHANGELOG.md)
failed=0
for doc in "${docs[@]}"; do
  if [[ ! -s "$doc" ]]; then
    echo "Missing or empty document: $doc" >&2
    failed=1
  fi
done

# Include bundled guides because the application loads them at runtime.
while IFS= read -r path; do
  case "$path" in
    data/library/*) ;;
    ''|*.md|tests/*|.github/*|scripts/check-docs.sh) continue ;;
  esac
  for doc in "${docs[@]}"; do
    if ! grep -Fxq "$doc" <<< "$changed"; then
      echo "Update $doc for product changes including $path (see AGENTS.md)." >&2
      failed=1
    fi
  done
  break
done <<< "$changed"
exit "$failed"
