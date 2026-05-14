#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REMOTE_URL=${1:-https://github.com/CaiJingLong/-github-workflow-permission-audit.git}

if ! command -v git >/dev/null 2>&1; then
  echo "git is required" >&2
  exit 1
fi

if ! command -v gh >/dev/null 2>&1; then
  echo "gh is required" >&2
  exit 1
fi

if [ ! -f "$ROOT_DIR/viewer.html" ]; then
  echo "viewer.html not found" >&2
  exit 1
fi

TMP_DIR=$(mktemp -d)
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

cp "$ROOT_DIR/viewer.html" "$TMP_DIR/index.html"
cat > "$TMP_DIR/README.md" <<'EOF'
# GitHub Workflow Permission Audit Viewer

This branch contains the static GitHub Pages deployment for the local JSON report viewer.
EOF

cd "$TMP_DIR"
git init -b gh-pages >/dev/null
git config user.name "${GIT_AUTHOR_NAME:-CaiJingLong}"
git config user.email "${GIT_AUTHOR_EMAIL:-14145407+CaiJingLong@users.noreply.github.com}"
git add index.html README.md
git commit -m "deploy: publish workflow report viewer" >/dev/null
git remote add origin "$REMOTE_URL"
git push -f origin gh-pages

gh api repos/CaiJingLong/-github-workflow-permission-audit/pages >/dev/null 2>&1 || \
  gh api repos/CaiJingLong/-github-workflow-permission-audit/pages -X POST -f 'source[branch]=gh-pages' -f 'source[path]=/' >/dev/null

echo "Deployed viewer.html to gh-pages"
