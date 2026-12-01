#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
python3 "$ROOT/scripts/package-corresponding-sources.py" "$@"
python3 "$ROOT/scripts/audit-publication.py" --require-corresponding-sources

echo "Release preflight passed. Upload the source archive and its checksum as additive assets; do not replace existing binary assets or move the release tag."
