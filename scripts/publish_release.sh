#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Uso: $0 <VERSION> (ejemplo: $0 2.1.2)" >&2
  exit 1
fi

VERSION="$1"
if ! echo "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "ERROR: Versión inválida '$VERSION'. Usa formato SemVer estricto X.Y.Z (ejemplo: 2.1.2)." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$REPO_ROOT"

# 1. Comprobar que el árbol Git no tenga conflictos sin resolver
if git ls-files -u | grep -q .; then
  echo "ERROR: Hay conflictos Git sin resolver en el índice. Resuélvelos antes de continuar." >&2
  exit 1
fi

PYTHON_BIN="python3"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

# 2. Escribir VERSION y sincronizar todas las plataformas
printf '%s\n' "$VERSION" > VERSION
"$PYTHON_BIN" scripts/sync_version.py --apply
"$PYTHON_BIN" scripts/sync_version.py --check

# 3. Validar catálogo acústico y copias sincronizadas
"$PYTHON_BIN" scripts/validate_speakers.py

# 4. Commit, tag anotado y push a main con tags
TAG_NAME="v${VERSION}"
if git rev-parse "$TAG_NAME" >/dev/null 2>&1; then
  echo "ERROR: El tag '${TAG_NAME}' ya existe localmente." >&2
  exit 1
fi

git add -A
git commit -m "chore(release): ${TAG_NAME}"
git tag -a "${TAG_NAME}" -m "OpenSpeaker EQ ${TAG_NAME}"
git push origin main --follow-tags

echo "Release ${TAG_NAME} enviada a GitHub. El workflow Auto Ecosystem Release publicará los binarios."
