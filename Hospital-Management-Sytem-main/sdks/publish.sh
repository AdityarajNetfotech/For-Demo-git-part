#!/usr/bin/env bash
# Meridian SDK Publisher — one-command publish for Python + Node packages.
#
# Usage:
#   PYPI_TOKEN=pypi-... NPM_TOKEN=npm_... ./publish.sh
#   or run interactively:    ./publish.sh
#
# Optional flags:
#   --python-only      publish only the Python wheel/sdist
#   --node-only        publish only the npm tarball
#   --test             use TestPyPI instead of PyPI (Python only)
#   --dry-run          rebuild artifacts and run twine check / npm pack but do not upload

set -euo pipefail

SDK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY_DIR="$SDK_DIR/python-webhook-verifier"
NODE_DIR="$SDK_DIR/node-webhook-verifier"

DO_PYTHON=true
DO_NODE=true
USE_TEST_PYPI=false
DRY_RUN=false

for arg in "$@"; do
  case "$arg" in
    --python-only) DO_NODE=false ;;
    --node-only)   DO_PYTHON=false ;;
    --test)        USE_TEST_PYPI=true ;;
    --dry-run)     DRY_RUN=true ;;
    -h|--help)
      grep '^# ' "$0" | sed 's/^# //'; exit 0 ;;
    *) echo "Unknown flag: $arg" >&2; exit 2 ;;
  esac
done

bold()  { printf "\033[1m%s\033[0m\n" "$1"; }
green() { printf "\033[32m%s\033[0m\n" "$1"; }
red()   { printf "\033[31m%s\033[0m\n" "$1" >&2; }
yellow(){ printf "\033[33m%s\033[0m\n" "$1"; }

# ───────── Python ─────────
publish_python() {
  bold "▶ Python · meridian-webhook-verifier"
  cd "$PY_DIR"

  echo "  • Cleaning old artifacts…"
  rm -rf dist/ build/ *.egg-info

  echo "  • Building wheel + sdist…"
  python -m build > /tmp/meridian_py_build.log 2>&1 || {
    red "Build failed. Tail of log:"; tail -n 20 /tmp/meridian_py_build.log; exit 1;
  }

  echo "  • Running twine check…"
  twine check dist/* > /tmp/meridian_py_check.log 2>&1 || {
    red "twine check failed:"; cat /tmp/meridian_py_check.log; exit 1;
  }
  green "  ✓ Build clean"

  echo "  • Running unit tests…"
  python -m pytest tests/ -q > /tmp/meridian_py_test.log 2>&1 || {
    red "Tests failed:"; tail -n 20 /tmp/meridian_py_test.log; exit 1;
  }
  green "  ✓ $(grep -E '^[0-9]+ passed' /tmp/meridian_py_test.log | head -1)"

  if $DRY_RUN; then
    yellow "  [dry-run] would run: twine upload dist/*"
    return
  fi

  if [ -z "${PYPI_TOKEN:-}" ]; then
    yellow "  PYPI_TOKEN env var not set."
    read -srp "  Paste your PyPI API token (input hidden): " PYPI_TOKEN
    echo
  fi
  [ -z "$PYPI_TOKEN" ] && { red "No token — aborting Python publish"; exit 1; }

  local repo_arg=()
  if $USE_TEST_PYPI; then
    repo_arg=(--repository testpypi)
    bold "  → Uploading to TestPyPI"
  else
    bold "  → Uploading to PyPI"
  fi

  twine upload "${repo_arg[@]}" dist/* \
    --username __token__ --password "$PYPI_TOKEN" --non-interactive
  green "  ✓ Python package published"
}

# ───────── Node ─────────
publish_node() {
  bold "▶ Node · @meridian/webhook-verifier"
  cd "$NODE_DIR"

  echo "  • Running unit tests…"
  node --test > /tmp/meridian_node_test.log 2>&1 || {
    red "Tests failed:"; tail -n 20 /tmp/meridian_node_test.log; exit 1;
  }
  green "  ✓ $(grep -E '^# pass' /tmp/meridian_node_test.log | head -1)"

  echo "  • Packing tarball…"
  rm -f ./*.tgz
  npm pack > /tmp/meridian_node_pack.log 2>&1 || {
    red "npm pack failed:"; tail -n 20 /tmp/meridian_node_pack.log; exit 1;
  }
  local tarball
  tarball="$(ls -t ./*.tgz | head -1)"
  green "  ✓ $(basename "$tarball")"

  if $DRY_RUN; then
    yellow "  [dry-run] would run: npm publish --access public"
    return
  fi

  if [ -z "${NPM_TOKEN:-}" ]; then
    yellow "  NPM_TOKEN env var not set."
    read -srp "  Paste your npm automation token (input hidden): " NPM_TOKEN
    echo
  fi
  [ -z "$NPM_TOKEN" ] && { red "No token — aborting Node publish"; exit 1; }

  local npmrc="$HOME/.npmrc.meridian.bak"
  [ -f "$HOME/.npmrc" ] && cp "$HOME/.npmrc" "$npmrc"
  echo "//registry.npmjs.org/:_authToken=$NPM_TOKEN" > "$HOME/.npmrc"

  bold "  → Publishing to npm (--access public)"
  if npm publish --access public; then
    green "  ✓ Node package published"
  else
    red "  npm publish failed."
    [ -f "$npmrc" ] && mv "$npmrc" "$HOME/.npmrc"
    exit 1
  fi
  [ -f "$npmrc" ] && mv "$npmrc" "$HOME/.npmrc" || rm -f "$HOME/.npmrc"
}

# ───────── main ─────────
bold "═══ Meridian SDK Publisher ═══"
$USE_TEST_PYPI && yellow "[mode] TestPyPI"
$DRY_RUN       && yellow "[mode] dry-run (no upload)"

$DO_PYTHON && publish_python
echo ""
$DO_NODE && publish_node

echo ""
bold "✓ Done"
echo ""
green "Verify:"
$DO_PYTHON && echo "  • https://pypi.org/project/meridian-webhook-verifier/"
$DO_NODE   && echo "  • https://www.npmjs.com/package/@meridian/webhook-verifier"
